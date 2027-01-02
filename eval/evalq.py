"""The eval queue: standard evals, one after another, without babysitting (SPEC §14.4).

    python -m eval.evalq add candidate runs/<run>/best.npz      # sim, trial, gauntlet, endless
    python -m eval.evalq add gauntlet runs/<run> --beams        # just one protocol
    python -m eval.evalq start          # the runner, in the background (it outlives the terminal)
    python -m eval.evalq                # what's running, what's next, verdicts
    python -m eval.evalq give [--now]   # the game is yours after the current run (or at once)
    python -m eval.evalq resume         # hand it back: evals go on where they stopped
    python -m eval.evalq give --game 2  # just one of the open games (`resume --game 2`)
    python -m eval.evalq up|down|hold|release|remove <job>
    python -m eval.evalq watch          # wait for news, say it and end (eval/watch.py)
    python -m eval.evalq judge <job>    # the verdict again (another baseline has been played)
    python -m eval.evalq cut            # HEAD is the next release: install its mod, queue its check
    python -m eval.evalq default <id>   # make this the default fighter (also to undo that)
    python -m eval.evalq train          # the training recipes, and what each waits for

The dashboard's Queue page does the same. Protocols, their sizes and their decision rules are
in eval/protocols.toml.

One runner plays one job at a time in each open game. Games 2 to 4 are optional: once
scripts/launch_game.ps1 has opened one and it's in a run, it takes the next job by itself
(docs/several-games.md). The runner:
- plays a frozen copy of the code (a git worktree at the commit the job was added on), so
  editing the repo doesn't disturb a running eval. The mod itself is live: it is shared;
- waits while another program uses the game, and leaves it alone while the queue is paused;
- goes on after an interruption where the job stopped;
- presses space when the game goes silent (an ending's prompt), and says so on the page when
  that doesn't help. A game it never heard from (it died while the runner was restarting) is
  found by its process id, and only pressed if a session log shows it was in a run lately;
- stops full runs early at the protocol's looks, and skips a plan's later steps when a policy
  came out worse;
- writes the verdict against each baseline, and makes a clear winner the default fighter
  ([adopt] in protocols.toml). What only the user can decide goes into news.jsonl, which `watch`
  and the page show.

A long eval is split into parts (`part` in its protocol), jobs of their own with the same `group`:
several games can play them at once, and baseline and candidate take turns. `Store.whole` is the
eval they add up to: that is what gets judged. Training and sim comparisons are jobs too, in a
lane of their own beside the games (eval/gpu.py).

Bot changes reach the evals as releases (`cut`, eval/releases.toml): jobs play the latest one, not
HEAD, so what is merged meanwhile doesn't make results incomparable.

Files, in data/evalq/: jobs/<id>.json (the order; the page and this CLI write it),
state/<id>.json, runner.json, runner-2.json... (only the runner writes them), settings.json,
verdicts/.

The runner reads protocols.toml again before it takes a job. A job keeps what it started with,
also when it goes on after an interruption: its state records its protocol, so a restarted runner
has that too (a job half-played before this was recorded goes on by the file). It is judged by it
as well. A file that can't be used is logged and the last good one stays.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import queue as stdqueue
import re
import socket
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

from bridge import games
from bridge.schema import DEFAULT_PORT, port_tag
from eval import fighters as F
from eval import verdict as V
from tools.names import stamp_of

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / "data" / "evalq"
PROTOCOLS = Path(__file__).parent / "protocols.toml"
LOCK_PORT = 8124               # held by the runner, so there is only one
ALIVE_S = 20.0                 # a runner that hasn't written for this long is gone
STALL_S, PRESS_EVERY_S, PRESSES = 90.0, 60.0, 6
CONNECT_S = 60.0               # no connection from the mod this long: the game isn't open
QUIT_S = 20.0                  # after `quit`: then the process is ended
RECENT_S = 1800.0              # a game heard from this lately was in a run, not at its menus
LOGS = ("eval", "agent", "demos", "takeover")        # data/<kind>: where sessions are logged
LOGGED_BYTES = 1024            # a raw log no bigger than this never heard from the game
TRIES = 3                      # attempts in a row without any progress before a job fails
OPTIONS = ("beams", "release", "shield", "standoff")
FINISHED = ("eval finished: type `quit`", "room eval finished: type `quit`")
OPEN = ("queued", "running")
GPU = "gpu"                    # the lane of training and sim comparisons
BOT = ("agent", "bridge", "mod", "eval/run_eval.py", "eval/run_rooms.py")   # what a release is of
SHOWN = 8                      # ended jobs that `status` lists
RELEASE_DAYS = 2.0             # changes to the bot that wait longer than this are worth a release


# --------------------------------------------------------------------------- protocols

def protocols(path: Path = PROTOCOLS) -> dict:
    """{"protocol": {id: ...}, "plan": {id: ...}, "fighter": {id: ...}}, with the fighters and
    releases of the files beside it: "against" (the default fighter and its references),
    "releases" (commits, the oldest first) and "adopt"."""
    with open(path, "rb") as f:
        c = tomllib.load(f)
    out = {k: {x["id"]: x for x in c.get(k, [])} for k in ("protocol", "plan", "fighter")}
    if c.get("adopt"):
        out["adopt"] = c["adopt"]
    if (file := path.with_name("fighters.toml")).exists():
        fs = F.load(file)
        out |= {"fighter": fs["fighter"], "against": [fs["default"], *fs["references"]]}
    if found := F.releases(path.with_name("releases.toml")):
        out["releases"] = [x["commit"] for x in found]
    return out


def to_beat(conf: dict) -> list[str]:
    """Who a new fighter is compared with, the default first."""
    return conf.get("against") or list(conf["fighter"])


def default(conf: dict) -> dict:
    return conf["fighter"][to_beat(conf)[0]]


def is_fighter(job: dict, f: dict) -> bool:
    return (job["policy"], sorted(job["options"])) == (f["policy"], sorted(f.get("options", [])))


NEEDED = {"protocol": ("title", "unit", "units", "minutes", "runner", "suite", "measure"),
          "plan": ("steps",), "fighter": ("policy",)}


def check(conf: dict, jobs: list[dict]) -> None:
    """Raises ValueError if the runner can't go by this: a file that is half written can still
    be good TOML."""
    for kind, keys in NEEDED.items():
        if kind != "plan" and not conf[kind]:
            raise ValueError(f"no [[{kind}]]")
        for name, x in conf[kind].items():
            if missing := [k for k in keys if k not in x
                           and not (k == "suite" and x.get("runner") == "sim")]:
                raise ValueError(f"{kind} {name} has no {', '.join(missing)}")
    for j in jobs:
        if j["status"] not in OPEN:
            continue
        if j["protocol"] not in conf["protocol"] and not j.get("lane"):
            raise ValueError(f"no protocol {j['protocol']}, which {j['id']} needs")
        if missing := [a for a in j["against"] if a not in conf["fighter"]]:
            raise ValueError(f"no fighter {', '.join(missing)}, which {j['id']} needs")


# --------------------------------------------------------------------------- files

def read_json(path: Path, default=None):
    for _ in range(5):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except (OSError, json.JSONDecodeError):    # being replaced right now
            time.sleep(0.02)
    return default


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(value, indent=1), encoding="utf-8")
    for i in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:        # Windows: someone is reading it
            if i == 19:
                raise
            time.sleep(0.02)


class Store:
    """The queue on disk."""

    def __init__(self, home: Path = HOME, root: Path = ROOT, conf: dict | None = None) -> None:
        self.home, self.root = home, root
        self.path = None if conf else PROTOCOLS            # a conf that was given stays
        self._stamp = stamp(self.path)                     # of the file `conf` is from
        self.conf = conf or protocols(self.path)
        self._unusable = ""
        self.started: dict[str, dict] = {}                 # job id -> the conf it started with
        self.counted: tuple[float, list[int]] = (0.0, [])  # see `bot_changes`
        self.lock = threading.RLock()        # between the games' players, in the runner
        self._since: dict[tuple[str, str], bool] = {}

    def reload(self) -> str:
        """Take up the protocols file as it is now. Returns what there is to log, if anything.
        `conf` is replaced, never changed: whoever holds the old one keeps it."""
        if self.path is None:
            return ""
        try:
            conf = protocols(self.path)
            check(conf, self.jobs())
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            why = f"can't use {self.path.name}, going on with the last good one: {e}"
            said, self._unusable = self._unusable, why
            return "" if said == why else why
        self._unusable = ""
        if conf == self.conf:
            return ""
        self.conf = conf
        return f"{self.path.name} changed: the next job goes by the new one"

    def refresh(self) -> str:
        """`reload`, but only if the file was written since it was last taken up: cheap enough
        for every request of the dashboard, which may make several at once."""
        with self.lock:
            now = stamp(self.path)
            if self.path is None or (now is not None and now == self._stamp):
                return ""
            news = self.reload()
            if not self._unusable:           # else looked at again: it may be half written
                self._stamp = now
            return news

    def for_job(self, job: dict) -> Store:
        """This store with the conf the job is played by: the one it started with if it has
        results already, else the current one. The job's own protocol is noted in `job`, for
        the caller to save: after a restart only that is left of what it started with."""
        view = copy.copy(self)
        key = job.get("group") or job["id"]
        if job["done"] or self.whole(job)["done"]:
            job.setdefault("as_started", self.whole(job).get("as_started"))
            view.conf = self.started[key] if key in self.started else self.as_played(job).conf
        self.started[key] = view.conf
        job["as_started"] = view.conf["protocol"][job["protocol"]]
        return view

    def as_played(self, job: dict) -> Store:
        """This store with the job's protocol as its state records it, if it does."""
        if not job.get("as_started"):
            return self
        view = copy.copy(self)
        view.conf = self.conf | {"protocol": self.conf["protocol"]
                                 | {job["protocol"]: job["as_started"]}}
        return view

    # ------------------------------------------------------------ jobs

    def job(self, jid: str) -> dict:
        """A job, or with a group's id the whole eval."""
        spec = read_json(self.home / "jobs" / f"{Path(jid).name}.json")
        if spec is None:
            if parts := self.parts(jid):
                return self.whole(parts[0])
            raise KeyError(jid)
        return self._with_state(spec)

    def parts(self, group: str) -> list[dict]:
        return sorted((j for j in self.jobs() if j.get("group") == group),
                      key=lambda j: j["part"]) if group else []

    def whole(self, job: dict, jobs: list[dict] | None = None) -> dict:
        """The eval a part belongs to, added up; any other job as it is. `job` itself counts as
        it was given: whoever plays it knows more than the disk."""
        if not job.get("group"):
            return job
        parts = [job if j["id"] == job["id"] else j for j in
                 (self.parts(job["group"]) if jobs is None else
                  sorted((j for j in jobs if j.get("group") == job["group"]),
                         key=lambda j: j["part"]))]
        has = {j["status"] for j in parts}
        status = next((s for s in ("running", "queued", "failed", "done") if s in has), "skipped")
        first = {k: v for k, v in parts[0].items() if k not in ("part", "pid", "reason")}
        whole = {**first, "id": job["group"], "status": status, "parts": len(parts),
                 "units": sum(j["units"] for j in parts), "done": sum(j["done"] for j in parts),
                 "seconds": sum(j["seconds"] for j in parts),
                 "results": [d for j in parts for d in j["results"]],
                 "looked": max(j.get("looked", 0) for j in parts),
                 "early": next((j["early"] for j in parts if j.get("early")), ""),
                 "reason": next((j["reason"] for j in parts if j["status"] == "failed"), "")}
        for k in ("as_started", "beside", "filling"):
            if found := next((j[k] for j in parts if j.get(k)), None):
                whole[k] = found
        if ended := [j["ended"] for j in parts if j.get("ended")]:
            whole["ended"] = max(ended)
        return whole

    def wholes(self) -> list[dict]:
        """Every eval once, however many parts it has."""
        jobs, seen, out = self.jobs(), set(), []
        for j in jobs:
            if (key := j.get("group") or j["id"]) not in seen:
                seen.add(key)
                out.append(self.whole(j, jobs))
        return out

    def _with_state(self, spec: dict) -> dict:
        state = read_json(self.home / "state" / f"{spec['id']}.json", {})
        return {"status": "queued", "done": 0, "results": [], "seconds": 0.0, **spec, **state}

    def jobs(self) -> list[dict]:
        """All jobs, in the order they'll be (or were) played."""
        specs = [read_json(p) for p in (self.home / "jobs").glob("*.json")]
        return sorted((self._with_state(s) for s in specs if s), key=lambda j: j["order"])

    def save_state(self, job: dict) -> None:
        keys = ("status", "done", "results", "seconds", "started", "ended", "reason", "verdicts",
                "tries", "pid", "early", "game", "beside", "as_started", "looked", "filling")
        write_json(self.home / "state" / f"{job['id']}.json", {k: job[k] for k in keys if k in job})

    def edit(self, jid: str, **changes) -> None:
        path = self.home / "jobs" / f"{Path(jid).name}.json"
        spec = read_json(path)
        if spec is None:
            if not (parts := self.parts(jid)):
                raise KeyError(jid)
            for j in parts:
                self.edit(j["id"], **changes)
            return
        write_json(path, spec | changes)

    def settings(self, game: int | None = None) -> dict:
        """Who has the games. With `game`: just that one."""
        s = {"paused": False, "give": "", **read_json(self.home / "settings.json", {})}
        if game is None:
            return s
        one = {} if s["paused"] else s.get("games", {}).get(str(game), {})
        return {"paused": s["paused"], "give": s["give"], **one}

    def runner(self, game: int = 1) -> dict:
        """What the runner last said about a game; `alive` tells if it's still there."""
        r = read_json(runner_file(self.home, game), {})
        return {**r, "alive": bool(r) and time.time() - r.get("time", 0) < ALIVE_S
                and r.get("state") != "stopped"}

    # ------------------------------------------------------------ what people do

    def give(self, now: bool = False, game: int | None = None) -> None:
        """The game goes to the user: after the current run, or right away. Every open game,
        or just one."""
        s, mine = self.settings(), {"paused": True, "give": "now" if now else "after_run"}
        if game is None:
            s = mine
        elif s["paused"]:                          # all of them are, already
            s = {"paused": False, "give": "", "games": {
                str(n): mine if n == game else {"paused": True, "give": s["give"]}
                for n in games.PORTS}}
        else:
            s["games"] = {**s.get("games", {}), str(game): mine}
        write_json(self.home / "settings.json", s)

    def resume(self, game: int | None = None) -> None:
        s = self.settings()
        left = {} if game is None else {
            str(n): self.settings(n) for n in games.PORTS
            if n != game and self.settings(n)["paused"]}
        left = {n: {"paused": True, "give": x["give"]} for n, x in left.items()}
        s = {"paused": False, "give": ""} | ({"games": left} if left else {})
        write_json(self.home / "settings.json", s)

    def move(self, jid: str, by: int) -> None:
        waiting = [j for j in self.jobs() if j["status"] == "queued"]
        i = next((i for i, j in enumerate(waiting) if j["id"] == jid), None)
        if i is None:
            raise ValueError("only a job that is waiting can be moved")
        k = i + by
        if 0 <= k < len(waiting):
            a, b = waiting[i], waiting[k]
            self.edit(a["id"], order=b["order"])
            self.edit(b["id"], order=a["order"])

    def remove(self, jid: str) -> None:
        """Takes a job off the queue, with the other parts of its eval. Its results stay in
        eval/results."""
        job = self.job(jid)
        every = self.parts(job.get("group", "")) or [job]
        if any(j["status"] == "running" for j in every):
            raise ValueError("it is training: end that first" if job.get("lane") else
                             "it is playing: take the game back first")
        for j in every:
            for folder in ("jobs", "state"):
                (self.home / folder / f"{j['id']}.json").unlink(missing_ok=True)

    def add(self, what: str, policy: str, options: list[str] | None = None,
            against: list[str] | None = None, units: int | None = None, head: bool = False,
            commit: str | None = None, init: str | None = None) -> list[dict]:
        """Queue a protocol, or every step of a plan. Returns the new jobs. `head`: play today's
        code instead of the latest release; nothing is compared with such results later.
        `commit` and `init`: the code and the start policy of its training, for the sim."""
        conf, fighters, options = self.conf, self.conf["fighter"], sorted(options or [])
        if policy == "default":
            policy = to_beat(conf)[0]
        if policy in fighters:
            options = sorted({*options, *fighters[policy].get("options", [])})
            policy = fighters[policy]["policy"]
        if bad := [o for o in options if o not in OPTIONS]:
            raise ValueError(f"unknown options: {', '.join(bad)}")
        path = self.root / policy
        if path.is_dir():
            path = path / ("best.npz" if (path / "best.npz").exists() else "policy.npz")
        if not path.is_file():
            raise ValueError(f"no policy at {policy}")
        policy = path.resolve().relative_to(self.root.resolve()).as_posix()
        steps = conf["plan"][what]["steps"] if what in conf["plan"] else [what]
        if bad := [s for s in steps if s not in conf["protocol"]]:
            raise ValueError(f"no protocol {', '.join(bad)}")
        if bad := [a for a in against or [] if a not in fighters]:
            raise ValueError(f"no fighter {', '.join(bad)} in fighters.toml")
        mine = {"policy": policy, "options": options}
        everyone = against if against is not None else to_beat(conf)
        others = [a for a in everyone if not is_fighter(mine, fighters[a])]
        now = git("rev-parse", "--short", "HEAD", cwd=self.root)
        out: list[dict] = []

        def put(pid: str, policy: str, options: list[str], against: list[str],
                after: str = "") -> list[dict]:
            p = conf["protocol"][pid]
            code = self.release_for(p, now, head)
            if p["runner"] == "floors" and not head:
                self.check_schema(policy, code)
            name = fighter_name(policy, options)
            jid = base = f"{time.strftime('%m%d-%H%M%S')}-{pid}-{name}"
            jobs, n = self.jobs(), 2
            while any(jid in (j["id"], j.get("group")) for j in jobs):
                jid, n = f"{base}-{n}", n + 1
            total = min(int(units or p["units"]), p["units"])
            spec = {"id": jid, "protocol": pid, "policy": policy, "options": options,
                    "name": name, "after": after, "hold": False,
                    # With `versus` or as a release it is compared with itself.
                    "against": ([a for a in everyone if is_fighter(
                                    {"policy": policy, "options": options}, fighters[a])]
                                if p.get("versus") or p.get("same_as") else against),
                    "units": total, "commit": code,
                    "policy_sha": file_sha(self.root / policy), "added": time.time()}
            if head:
                spec["head"] = True
            if p["runner"] == "sim":
                spec |= {"lane": GPU, "kind": "sim", "commit": commit or now, "margin": p["margin"],
                         "against": [], "versus": self.sim_rivals(policy, init, everyone)}
            size = p.get("part")
            sizes = [min(size, total - i) for i in range(0, total, size)] if size else [total]
            return [spec] if len(sizes) == 1 else [
                {**spec, "id": f"{jid}-part{k}", "group": jid, "part": k, "units": n}
                for k, n in enumerate(sizes, 1)]

        def write(batches: list[list[dict]]) -> None:
            """Several evals at once take turns, part by part."""
            order = max((j["order"] for j in self.jobs()), default=0)
            turns = sorted((spec for b in batches for spec in b), key=lambda s: s.get("part", 0))
            for i, spec in enumerate(turns, order + 1):
                spec["order"] = i
                write_json(self.home / "jobs" / f"{spec['id']}.json", spec)
            out.extend(turns)

        previous = ""
        for pid in steps:
            p, batches = conf["protocol"][pid], []
            if p["runner"] == "sim" and not self.sim_rivals(policy, init, everyone):
                continue                                 # nobody to compare it with
            if p.get("play_baseline") and others:
                f = fighters[others[0]]
                code = self.release_for(p, now, head)
                waiting = any(j["status"] in OPEN and is_fighter(j, f) and not j.get("head")
                              and self.kind(j["protocol"]) == self.kind(pid)
                              and self.era(pid, j["commit"]) == self.era(pid, code)
                              and j["units"] >= p["units"] for j in self.wholes())
                if not waiting and not self.results(others[0], pid, code):
                    # After the same trial: it plays the same code.
                    batches.append(put(pid, f["policy"], sorted(f.get("options", [])), [],
                                       previous if "trial" in previous else ""))
            batches.append(put(pid, policy, options, others, previous))
            previous = batches[-1][0].get("group") or batches[-1][0]["id"]
            write(batches)
        return out

    def add_training(self, recipe: dict) -> dict:
        """A training run (train/recipes.toml). What it makes goes through `candidate`."""
        now = git("rev-parse", "--short", "HEAD", cwd=self.root)
        jobs = self.jobs()
        plain = json.loads(json.dumps(recipe, default=str))              # dates as text
        spec = {"id": f"{time.strftime('%m%d-%H%M%S')}-train-{recipe['name']}", "lane": GPU,
                "kind": "train", "protocol": "train", "recipe": plain, "policy": "",
                "options": [], "name": recipe["name"], "after": "", "hold": False, "against": [],
                "units": 1, "commit": now, "policy_sha": "", "added": time.time(),
                "order": max((j["order"] for j in jobs), default=0) + 1}
        write_json(self.home / "jobs" / f"{spec['id']}.json", spec)
        return spec

    def sim_rivals(self, policy: str, init: str | None, against: list[str]) -> list[str]:
        """Policies for a sim comparison, the one its training started from first."""
        if init is None:
            conf = read_json((self.root / policy).parent / "config.json", {})
            init = conf.get("ppo", {}).get("init") or ""
        m = re.search(r"runs/[^/]+/[^/]+\.npz$", init.replace("\\", "/"))
        first = [m.group(0)] if m and (self.root / m.group(0)).is_file() else []
        rest = [self.conf["fighter"][a]["policy"] for a in against]
        return [p for p in dict.fromkeys(first + rest) if p != policy]

    def release_for(self, p: dict, now: str, head: bool = False) -> str:
        """The code a job of this protocol plays."""
        since = p.get("since")
        found = self.conf.get("releases")
        return found[-1] if found and not head and "release" in _list(since) else now

    def check_schema(self, policy: str, commit: str) -> None:
        """A policy trained on a newer layout than the release's can't play in it."""
        try:
            import numpy as np
            with np.load(self.root / policy, allow_pickle=False) as z:
                has = json.loads(str(z["descriptor"]))["schema_version"]
            text = git("show", f"{commit}:bridge/schema.py", cwd=self.root)
            knows = int(re.search(r"(?m)^SCHEMA_VERSION\s*=\s*(\d+)", text).group(1))
        except (OSError, KeyError, ValueError, TypeError, AttributeError,
                subprocess.SubprocessError):
            return                                       # it will say so itself when it loads
        if has > knows:
            raise ValueError(f"{policy} is on schema v{has}, the release {commit} on v{knows}: "
                             "cut a release first (`cut`)")

    # ------------------------------------------------------------ results

    def kind(self, pid: str) -> str:
        """The protocol whose results these are: a release check plays endless runs."""
        return self.conf["protocol"].get(pid, {}).get("same_as", pid)

    def era(self, protocol: str, commit: str) -> int:
        """How many of the protocol's `since` commits this code has. Only results of the same
        era compare."""
        commits = [c for s in _list(self.conf["protocol"][protocol].get("since"))
                   for c in (self.conf.get("releases", []) if s == "release" else [s])]
        return sum(self._has(c, commit) for c in commits)

    def _has(self, since: str, commit: str) -> bool:
        if (since, commit) not in self._since:
            self._since[since, commit] = subprocess.run(
                ["git", "merge-base", "--is-ancestor", since, commit], cwd=self.root,
                capture_output=True, stdin=subprocess.DEVNULL, timeout=120).returncode == 0
        return self._since[since, commit]

    def recent(self, protocol: str, commit: str) -> bool:
        """Is this code from after the protocol's first `since`? Without one, all is alike."""
        return self.era(protocol, commit) > 0

    def results(self, fighter: str, protocol: str, commit: str = "HEAD", back: int = 0,
                partial: bool = False) -> list[Path]:
        """A baseline's results dirs for a protocol, to compare with what `commit` plays: listed
        ones, and finished evals. Only from the same era; `back` = 1: from the one before.
        `partial`: also what an eval that is still being played has so far."""
        f, protocol = self.conf["fighter"][fighter], self.kind(protocol)
        era = self.era(protocol, commit) - back
        dirs = [p for g in f.get("results", {}).get(protocol, []) for p in sorted(self.root.glob(g))
                if (p / "results.jsonl").exists() and era == 0]
        full = self.conf["protocol"][protocol]["units"]          # not from a short try-out
        for j in self.wholes():
            if j["units"] >= full and self.kind(j["protocol"]) == protocol and is_fighter(j, f) \
                    and (j["status"] == "done" or partial and j["status"] in OPEN) \
                    and not j.get("head") and self.era(protocol, j["commit"]) == era:
                dirs += [d for x in j["results"]
                         if ((d := self.root / x) / "results.jsonl").exists() or not partial]
        return dirs

    def baseline(self, fighter: str, job: dict, partial: bool = False) -> list[Path]:
        """What `job` is compared with, and whose seeds it replays."""
        p = self.conf["protocol"][job["protocol"]]
        return self.results(fighter, p.get("versus", job["protocol"]), job["commit"],
                            1 if p.get("same_as") else 0, partial)

    def seeds(self, job: dict) -> list[Path]:
        """Results whose seeds a floors job replays: the protocol's own list for code from after
        its `since`, so that a new baseline and a candidate can play at the same time; else the
        baseline's. A part gets a list of its own."""
        p = self.conf["protocol"][job["protocol"]]
        if p.get("seeds_from") and self.recent(job["protocol"], job["commit"]):
            dirs = [d for g in p["seeds_from"] for d in sorted(self.root.glob(g))]
        else:
            dirs = self.baseline(job["against"][0], job) if job["against"] else []
        return [self.slice(job, dirs)] if dirs and job.get("part") else dirs

    def slice(self, job: dict, dirs: list[Path]) -> Path:
        """The seeds of this part, as a results folder for `--seeds-from`. Written once: the
        seeds of a half-played part must not change."""
        out = self.home / "seeds" / job["id"]
        if not (out / "results.jsonl").exists():
            start = sum(j["units"] for j in self.parts(job["group"]) if j["part"] < job["part"])
            every = list(dict(V.stage_rows(dirs)))[start:start + job["units"]]
            out.mkdir(parents=True, exist_ok=True)
            (out / "results.jsonl").write_text("".join(json.dumps(
                {"seed": f"{s[:4]} {s[4:]}" if len(s) == 8 else s, "outcome": "seed",
                 "stage_reached": 0}) + "\n" for s in every), encoding="utf-8")
        return out

    def verdicts(self, jid: str) -> dict:
        return read_json(self.home / "verdicts" / f"{Path(jid).name}.json", {})

    # ------------------------------------------------------------ news

    def tell(self, text: str, decide: bool = False) -> None:
        """Something the user should hear of. `decide`: it waits for an answer."""
        with self.lock, open(self.home / "news.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": time.time(), "text": text, "decide": decide},
                               ensure_ascii=False) + "\n")

    def news(self, last: int = 0) -> list[dict]:
        path = self.home / "news.jsonl"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        return [json.loads(x) for x in lines[-last:] if x.strip()]


def _list(x) -> list:
    return [] if not x else [x] if isinstance(x, str) else list(x)


def stamp(path: Path | None) -> tuple[int, int] | None:
    """Tells one writing of a file from another. None: no file to look at."""
    try:
        s = path.stat() if path else None
    except OSError:
        return None
    return s and (s.st_mtime_ns, s.st_size)


def knows(code: Path, flag: str) -> bool:
    """Whether that copy of the code has this `eval.run_eval` flag (jobs play old commits, too)."""
    path = code / "eval" / "run_eval.py"
    return path.exists() and f'"{flag}"' in path.read_text(encoding="utf-8")


def runner_file(home: Path, game: int) -> Path:
    return home / ("runner.json" if game == 1 else f"runner-{game}.json")


def fighter_name(policy: str, options: list[str]) -> str:
    p = Path(policy)
    return "-".join([p.parent.name if p.stem in ("best", "policy") else p.stem, *options])


def file_sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:12]


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          stdin=subprocess.DEVNULL, timeout=120).stdout.strip()


def uncommitted(root: Path = ROOT) -> list[str]:
    """Code with local edits: a job plays the commit, so these aren't in it."""
    out = git("status", "--porcelain", "--untracked-files=no", "--", "agent", "bridge", "eval",
              cwd=root)
    return [line[3:] for line in out.splitlines() if line.strip()]


# --------------------------------------------------------------------------- progress

def rows_of(job: dict, root: Path = ROOT) -> list[dict]:
    out = []
    for d in job["results"]:
        path = root / d / "results.jsonl"
        if path.exists():
            out += [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()
                    if x.strip()]
    return out


def ended_gauntlets(rows: list[dict]) -> set[str]:
    from eval.gauntlet import LEGS
    return {r["gauntlet"] for r in rows
            if r["leg"] == len(LEGS) or r["outcome"] not in ("success", "empty")}


def progress(job: dict, protocol: dict, rows: list[dict]) -> int:
    """How many units the job has played."""
    if protocol["measure"] == "gauntlet":
        return len(ended_gauntlets(rows))
    if protocol["runner"] == "rooms":
        return len({r["challenge"] for r in rows})
    return sum(r["outcome"] not in V.NOT_PLAYED for r in rows)


def next_challenge(suite: Path, rows: list[dict]) -> int:
    """Where a room suite goes on (1-based): after the last challenge played, or at the first
    room of the gauntlet that was cut short."""
    with open(suite, "rb") as f:
        cs = tomllib.load(f)["challenge"]
    ids = [c["id"] for c in cs]
    done = {r["challenge"] for r in rows}
    ended = ended_gauntlets(rows) if rows and "gauntlet" in rows[0] else set()
    for i, c in enumerate(cs):
        if c["gauntlet"] not in ended if "gauntlet" in c else ids[i] not in done:
            return i + 1
    return len(cs) + 1


# --------------------------------------------------------------------------- runner

def port_busy(port: int = DEFAULT_PORT) -> bool:
    """Someone (another eval, the agent, a recording) is listening for the mod."""
    with socket.socket() as s:
        if sys.platform == "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def press_script(*args: str) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ROOT / "tools" / "press_space.ps1"), *args],
                       capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=30)
    return r.stdout.strip()


def running_games() -> dict[int, dict] | None:
    """The open copies of the game, as `games.find_process` takes them. None: couldn't ask."""
    try:
        rows = json.loads(press_script("-List"))
        return {int(r["pid"]): {"start": float(r["start"]), "ports": list(r["ports"])}
                for r in rows}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def press_space(game: int = 1) -> str:
    """Press space in this game's window, and in no other."""
    procs = running_games()
    if procs is None:
        return "couldn't list the open games: no key pressed"
    pid, why = games.find_process(game, procs)
    if pid is None:
        return why
    return press_script("-Port", str(games.PORTS[game]), "-ProcessId", str(pid))


def last_heard(port: int, root: Path = ROOT) -> float:
    """When a session log last got something from the game on this port (0: never)."""
    newest = 0.0
    tag = re.compile(r"\d{8}-\d{6}" + re.escape(port_tag(port)))
    for kind in LOGS:
        folder = root / "data" / kind
        if not folder.is_dir():
            continue
        found = 0
        for d in sorted((d for d in folder.iterdir() if tag.fullmatch(stamp_of(d.name))),
                        reverse=True):
            times = [f.stat().st_mtime for f in d.glob("chunk_*.npz")]
            raw = d / "raw.jsonl.gz"
            if raw.exists() and (times or raw.stat().st_size > LOGGED_BYTES):
                times.append(raw.stat().st_mtime)
            if times:
                newest, found = max(newest, *times), found + 1
            if found >= 3:                  # by name: the last few are enough
                break
    return newest


def was_in_a_run(game: int, root: Path = ROOT, procs: dict[int, dict] | None = None,
                 home: Path | None = None) -> bool:
    """Whether the open game was lately in a run. From outside, a game at its menus looks like
    one stopped on a death screen, and a space there could start a run in any save slot."""
    procs = running_games() if procs is None else procs
    if procs is None:
        return False
    pid, _ = games.find_process(game, procs, home)
    if pid is None:
        return False
    heard = last_heard(games.PORTS[game], root)
    return heard > procs[pid]["start"] and time.time() - heard < RECENT_S


class Blocked(Exception):
    """The job can't start now; another one may."""


class Runner:
    """Plays the queue in one game. Game 1 is taken to be there; the others only play while
    they're open and in a run, so a job is never stuck waiting for it."""

    def __init__(self, store: Store, busy: Callable[[], bool] | None = None,
                 press: Callable[[], str] | None = None, poll: float = 0.5, game: int = 1,
                 is_open: Callable[[], bool] | None = None,
                 in_a_run: Callable[[], bool] | None = None,
                 had_a_run: Callable[[], bool] | None = None) -> None:
        self.store, self.poll, self.game, self.port = store, poll, game, games.PORTS[game]
        self.busy = busy or (lambda: port_busy(self.port))
        self.press = press or (lambda: press_space(self.game))
        self.had_a_run = had_a_run or (lambda: was_in_a_run(self.game, self.store.root))
        self._silent, self._pressed, self._presses = 0.0, 0.0, 0     # while waiting for it
        self.is_open = is_open or (lambda: game == 1 or games.is_open(game))
        self.in_a_run = in_a_run or (lambda: game == 1 or games.in_a_run(self.port))
        self.peers: list[Runner] = []
        self.playing = False
        self._fits: dict[str, bool] = {}
        self._mods: dict[str, str | None] = {}
        self.needs_you = ""
        self.log_path = store.home / "runner.log"
        self._beat = 0.0
        self._said: dict = {}
        self._lock = threading.Lock()

    def say(self, text: str) -> None:
        where = "" if self.game == 1 else f"[game {self.game}] "
        print(f"{time.strftime('%m-%d %H:%M:%S')} {where}{text}", flush=True)

    def beat(self, state: str, job: dict | None = None, force: bool = False, **more) -> None:
        same = self._said.get("state") == state and self._said.get("needs_you") == self.needs_you
        if same and not force and time.time() - self._beat < 2.0:
            return
        self._beat = time.time()
        self._said = {"pid": os.getpid(), "state": state, "job": job["id"] if job else "",
                      "needs_you": self.needs_you, **more}
        self._write()

    def _write(self) -> None:
        with self._lock:
            write_json(runner_file(self.store.home, self.game), {"time": time.time(), **self._said})

    def _keep_alive(self) -> None:
        while True:                    # judging a long eval takes longer than ALIVE_S
            time.sleep(ALIVE_S / 4)
            if self._said and self._said["state"] != "stopped":
                self._write()

    # ------------------------------------------------------------ loop

    def run(self, once: bool = False) -> None:
        if self.game == 1:
            self.recover()
        self.say("runner started")
        threading.Thread(target=self._keep_alive, daemon=True).start()
        try:
            while True:
                played = self.turn()
                if once and not played:
                    return
                if not played:
                    time.sleep(2.0)
        finally:
            self.beat("stopped", force=True)

    def recover(self) -> None:
        """A runner that died mid-job left it `running`: end its eval and queue it again."""
        for job in self.store.jobs():
            if job["status"] == "running" and not job.get("lane"):
                if job.get("pid"):
                    end_orphan(job["pid"], self.store.home)
                job["status"] = "queued"
                self.store.save_state(job)

    def turn(self) -> bool:
        """Play the next job, if there is one and the game is free. False: nothing to do."""
        if not self.is_open():
            self._heard()
            self.needs_you = ""
            self.beat("closed")
            return False
        if self.store.settings(self.game)["paused"]:
            self._heard()
            self.needs_you = ""
            self.beat("paused")
            return False
        with self.store.lock:
            if news := self.store.reload():
                self.say(news)
            job, closed, reasons = self.pick()
        if closed:
            return True                                 # skipped: look at the next one
        if job is None:
            self.needs_you = ""
            self.beat("idle", blocked=reasons)
            return False
        if self.busy():
            self.needs_you = ""
            self.beat("busy", job)
            return False
        if not self.in_a_run():
            self.needs_you = (f"Game {self.game} is open but not in a run: choose save slot "
                              f"{games.SLOTS[self.game]} and start one.")
            self.unstick()
            self.beat("waiting", job)
            return False
        self._heard()
        self.needs_you = ""
        with self.store.lock:                           # another game may have taken it
            job, closed, _ = self.pick()
            if job is None or closed:
                return True
            job |= {"status": "running", "pid": 0, "reason": "", "game": self.game}
            shared, self.store = self.store, self.store.for_job(job)
            self.store.save_state(job)
        self.playing = True
        try:
            self.play(job)
        finally:
            self.playing, self.store = False, shared
        return True

    def _heard(self) -> None:
        self._silent, self._pressed, self._presses = 0.0, 0.0, 0

    def unstick(self) -> None:
        """While waiting for a run: a game that died with no runner listening (a restart)
        doesn't call in by itself."""
        now = time.time()
        self._silent = self._silent or now
        if self._presses < PRESSES and now - self._silent > STALL_S \
                and now - self._pressed > PRESS_EVERY_S and self.had_a_run():
            said = self.press()
            self._presses, self._pressed = self._presses + 1, now
            self.say(f"not heard from the game for {now - self._silent:.0f} s: {said} "
                     f"(try {self._presses})")
        if self._presses >= PRESSES:
            self.needs_you = f"{self.name} is stuck, and pressing space didn't help."

    def pick(self) -> tuple[dict | None, bool, dict]:
        """The next job this game can play; whether one was closed instead; why others wait."""
        reasons = {}
        for job in self.store.jobs():
            if job["status"] != "queued" or job["hold"] or job.get("lane"):
                continue
            try:
                if job["protocol"] not in self.store.conf["protocol"]:
                    raise Blocked(f"no protocol {job['protocol']} in the protocols file")
                if not self.ready(job):
                    return None, True, reasons
                if not self.fits(job["commit"]):
                    raise Blocked("its code is from before several games: it plays in game 1")
                return job, False, reasons
            except Blocked as e:
                reasons[job["id"]] = str(e)
        return None, False, reasons

    def fits(self, commit: str) -> bool:
        """Older code names its folders without the port, so results of several games would get
        each other's logs. It only plays in game 1."""
        if self.game == 1:
            return True
        if commit not in self._fits:
            try:
                self._fits[commit] = "def port_tag" in git("show", f"{commit}:bridge/schema.py",
                                                           cwd=self.store.root)
            except subprocess.CalledProcessError:
                self._fits[commit] = False
        return self._fits[commit]

    def baseline_open(self, job: dict) -> str:
        """The job, still to finish, that plays this job's first baseline."""
        base, kind = self.store.conf["fighter"][job["against"][0]], self.store.kind
        return next((j["id"] for j in self.store.wholes()
                     if j["id"] != job["id"] and j["status"] in OPEN and is_fighter(j, base)
                     and not j.get("lane") and kind(j["protocol"]) == kind(job["protocol"])
                     and self.store.era(job["protocol"], j["commit"])
                     == self.store.era(job["protocol"], job["commit"])), "")

    def ready(self, job: dict) -> bool:
        """False if the job was closed instead (its plan ended). Raises Blocked."""
        if job.get("after"):
            try:
                before = self.store.job(job["after"])
            except KeyError:
                before = None                           # removed: nothing to wait for
            if before and before["status"] in OPEN:
                raise Blocked(f"waits for {before['id']}")
            if before and before["status"] in ("failed", "skipped"):
                was = "failed" if before["status"] == "failed" else "was skipped"
                self.close(job, "skipped", f"the step before it {was}")
                return False
            who, first = next(iter(self.store.verdicts(before["id"]).items()), ("", None)) \
                if before else ("", None)
            if before and before["against"] and not first and (b := self.baseline_open(before)):
                raise Blocked(f"waits for the verdict of the step before, which needs {b}")
            if first and first.get("call") == "worse":
                self.close(job, "skipped", {
                    "trial": "the trial found a problem",
                    "sim": "worse in the sim than the policy it was trained from",
                }.get(who, f"worse than {who} in the step before"))
                return False
        if job["against"] and self.protocol(job)["runner"] == "floors" \
                and not self.store.seeds(job):
            versus = self.protocol(job).get("versus", job["protocol"])
            raise Blocked(f"no {versus} results of {job['against'][0]} yet, whose seeds "
                          "it replays")
        policy = self.store.root / job["policy"]
        if not policy.exists() or file_sha(policy) != job["policy_sha"]:
            self.close(job, "failed", f"{job['policy']} changed since the job was added")
            return False
        if why := self.wrong_mod(job["commit"]):
            raise Blocked(why)
        return True

    def wrong_mod(self, commit: str) -> str:
        """Why the mod that is installed doesn't go with this code, or "". The games load one mod
        for all jobs (tools/mod_release.py)."""
        from tools import mod_release
        has = mod_release.installed(self.store.root)
        if not has or mod_release.loads(root=self.store.root)[0] == "checkout":
            return ""                                    # nobody knows
        if commit not in self._mods:
            try:
                self._mods[commit] = mod_release.mod_version(commit, self.store.root)
            except (OSError, ValueError, subprocess.SubprocessError):
                self._mods[commit] = None
        needs = self._mods[commit]
        return "" if needs in (None, has["mod_version"]) else (
            f"it needs mod {needs}, and {has['mod_version']} is installed "
            f"(python -m tools.mod_release {commit}, then reload it in the games)")

    def close(self, job: dict, status: str, reason: str = "") -> None:
        job |= {"status": status, "reason": reason, "ended": time.time()}
        self.store.save_state(job)
        self.say(f"{job['id']} {status}{': ' + reason if reason else ''}")

    def protocol(self, job: dict) -> dict:
        return self.store.conf["protocol"][job["protocol"]]

    # ------------------------------------------------------------ one job

    def code(self, commit: str) -> Path:
        """A frozen copy of the repo at this commit."""
        path = self.store.home / "code" / commit
        with self.store.lock:
            if not path.exists():
                git("worktree", "add", "--detach", str(path), commit, cwd=self.store.root)
        return path

    def argv(self, job: dict, code: Path) -> list[str]:
        p, rows = self.protocol(job), rows_of(job, self.store.root)
        suite = code / "eval" / "suites" / f"{p['suite']}.toml"
        module = "eval.run_rooms" if p["runner"] == "rooms" else "eval.run_eval"
        out = [sys.executable, "-P", "-u", "-m", module, "--suite", str(suite),
               "--policy", job["policy"], *(f"--{o}" for o in job["options"])]
        if p["runner"] == "rooms":
            start = next_challenge(suite, rows)
            out += ["--start", str(start)]
            if job["units"] < p["units"]:
                from eval.gauntlet import LEGS
                last = job["units"] * (len(LEGS) if p["measure"] == "gauntlet" else 1)
                out += ["--only", str(max(last - start + 1, 1))]
            return out
        if not p.get("abilities", True) and knows(code, "--no-abilities"):
            out.append("--no-abilities")
        base = self.store.seeds(job)
        if base:
            out += ["--seeds-from", *map(str, base)]
            if job["results"]:
                out += ["--except", *(str(self.store.root / d) for d in job["results"])]
        if job["done"] and knows(code, "--played"):
            out += ["--played", str(job["done"])]        # so that the screen says 21/75
        return [*out, "--seeds", str(job["units"] - job["done"])]

    def play(self, job: dict) -> None:
        p = self.protocol(job)
        try:
            code = self.code(job["commit"])
            argv = self.argv(job, code)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            job["status"] = "queued"                   # not left as running
            self.settle(job, p, job["done"], False, [f"couldn't start: {e}"])
            return
        if self.game != 1:
            argv += ["--port", str(self.port)]
        env = dict(os.environ, PYTHONPATH=str(code), PYTHONIOENCODING="utf-8",
                   TBOI_REV=job["commit"],
                   TBOI_RESULTS=str(self.store.root / "eval" / "results"))
        proc = subprocess.Popen(argv, cwd=self.store.root, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", bufsize=1)
        lines: stdqueue.Queue[str] = stdqueue.Queue()
        threading.Thread(target=lambda: [lines.put(x.rstrip("\n")) for x in proc.stdout],
                         daemon=True).start()
        before, spent, t0 = job["done"], job["seconds"], time.time()
        job |= {"status": "running", "pid": proc.pid, "reason": "",
                "started": job.get("started") or t0}
        self.store.save_state(job)
        self.say(f"{job['id']}: {' '.join(argv[4:])}")
        log = open(self.store.home / f"{job['id']}.log", "a", encoding="utf-8")
        sent: dict[str, float] = {}
        tail: list[str] = []
        moved, pressed, presses, connected, status = time.time(), 0.0, 0, False, ""
        asked = False                          # the user wanted the game back

        def tell(line: str) -> None:
            if line not in sent:
                sent[line] = time.time()
                try:
                    proc.stdin.write(line + "\n")
                    proc.stdin.flush()
                except OSError:
                    pass                       # it has just ended

        try:
            while proc.poll() is None or not lines.empty():
                fresh = False
                while not lines.empty():
                    line = lines.get_nowait()
                    if not line.startswith("updates/s"):
                        tail = [*tail[-20:], line]
                        log.write(line + "\n")
                        log.flush()
                    else:
                        status = line
                    if line.startswith(("updates/s", "---", "===", "mod connected", "resumed")):
                        moved, connected, presses, self.needs_you = time.time(), True, 0, ""
                    if m := re.search(r"results -> (.+)$", line):
                        job["results"] = [*job["results"], self.rel(m.group(1).strip())]
                        fresh = True
                    if line.startswith("---"):
                        fresh = True
                    if line.strip() in FINISHED:
                        tell("quit")
                if fresh:
                    job["done"] = progress(job, p, rows_of(job, self.store.root))
                    job["seconds"] = spent + time.time() - t0
                    if any(r.playing for r in self.peers):
                        job["beside"] = True
                    self.store.save_state(job)
                    if self.look(job, p):
                        tell("finish")               # the eval's other parts see it, too
                want = self.store.settings(self.game)
                if want["paused"] and proc.poll() is None:
                    asked = True
                    tell("quit" if want["give"] == "now" else "finish")
                if "quit" in sent and time.time() - sent["quit"] > QUIT_S and proc.poll() is None:
                    proc.terminate()
                idle = time.time() - moved
                due = idle > STALL_S and "quit" not in sent \
                    and time.time() - pressed > PRESS_EVERY_S and presses < PRESSES
                if not connected and idle > CONNECT_S:
                    self.needs_you = (f"{self.name} is stuck, and pressing space didn't help."
                                      if presses >= PRESSES else
                                      f"{self.name} isn't connected: open it and start or "
                                      "continue a run.")
                    # Never heard: it may have died while the runner was restarting.
                    due = due and not want["paused"] and self.had_a_run()
                else:
                    due = due and connected
                if due:
                    said = self.press()
                    presses, pressed = presses + 1, time.time()
                    self.say(f"no sign of the game for {idle:.0f} s: {said} (try {presses})")
                    if "no isaac window" in said:
                        self.needs_you, presses = f"{self.name} is closed: open it and choose " \
                                                  "Continue.", PRESSES
                    elif presses >= PRESSES:
                        self.needs_you = f"{self.name} is stuck, and pressing space didn't help."
                self.beat("playing", job, status=status, tail=tail[-6:], idle=round(idle))
                time.sleep(self.poll)
        finally:
            if proc.poll() is None:            # the runner itself is stopping
                proc.terminate()
            log.close()
            job["seconds"] = spent + time.time() - t0
            # An attempt that ended before its first result has nothing to go on from.
            job["results"] = [d for d in job["results"]
                              if (self.store.root / d / "results.jsonl").exists()]
            job["done"] = progress(job, p, rows_of(job, self.store.root))
            job["pid"] = 0                     # still `running`: no other game may take it
            self.store.save_state(job)
        self.needs_you = ""
        self.settle(job, p, before, asked, tail)

    @property
    def name(self) -> str:
        return "The game" if self.game == 1 else f"Game {self.game}"

    def rel(self, path: str) -> str:
        try:
            return Path(path).resolve().relative_to(self.store.root.resolve()).as_posix()
        except ValueError:
            return Path(path).as_posix()

    def target(self, job: dict) -> int:
        """Units to play: a replay can't have more runs than its baseline has seeds."""
        if self.protocol(job)["runner"] == "floors":
            base = self.store.seeds(job)
            return min(job["units"], len(dict(V.stage_rows(base)))) if base else job["units"]
        return job["units"]

    def look(self, job: dict, p: dict) -> bool:
        """At a planned look, whether the question is settled already. The runs that count are
        those whose seed both sides have played: the baseline may still be playing, too."""
        limits = {int(n): float(x) for n, x in p.get("looks", [])}
        if not limits or not job["against"]:
            return False
        whole = self.store.whole(job)
        if whole.get("early"):
            return True
        # The default fighter plays all of it: others are compared with these runs.
        if whole.get("filling") or is_fighter(job, default(self.store.conf)):
            return False
        cand = [d for x in whole["results"]
                if ((d := self.store.root / x) / "results.jsonl").exists()]
        base = self.store.baseline(job["against"][0], job, partial=True)
        n = V.shared_seeds(base, cand) if base and cand else 0
        due = max((x for x in limits if x <= n), default=0)
        if due <= whole.get("looked", 0) or due >= max(limits):
            return False
        job["looked"] = due
        try:
            v = V.judge(p["measure"], base, cand, limits[due], **self.how(p))
        except (ValueError, SystemExit, OSError) as e:
            self.say(f"{whole['id']}: couldn't look after {n}: {e}")
            return False
        self.say(f"{whole['id']} after {n}: {v.text}")
        ahead = v.main["diff"] * (v.main["better"] or 1) > 0
        if v.call != "unclear":
            job["early"] = f"clearly {v.call} after {n} {p['unit']}"
        elif due == p.get("futile_at") and not ahead:
            job["early"] = f"not ahead after {n} {p['unit']}, so very unlikely to end up better"
        self.store.save_state(job)
        return bool(job.get("early"))

    @staticmethod
    def how(p: dict) -> dict:
        """The protocol's options for its judge."""
        return {k: p[k] for k in ("line", "guard") if k in p} \
            | ({"layers": True} if p.get("versus") else {})

    def settle(self, job: dict, p: dict, before: int, asked: bool, tail: list[str]) -> None:
        """After its process ended: done, on again later, or failed."""
        early = job.get("early") or self.store.whole(job).get("early", "")
        if job["done"] >= self.target(job) or early:
            with self.store.lock:                       # of several parts, one is the last
                others = [j for j in self.store.parts(job.get("group", ""))
                          if j["id"] != job["id"]]
                for j in others:
                    if early and j["status"] == "queued":
                        self.close(j, "skipped" if not j["done"] else "done", early)
                last = early and not any(j["status"] == "running" for j in others) \
                    or not any(j["status"] in OPEN for j in others)
                if not last:
                    self.close(job, "done", early)
            if last:
                whole = self.store.whole(job)
                self.beat("judging", job, force=True)
                self.judge(whole, p)
                self.close(job, "done", early)
                self.act(self.store.whole(job))
                self.judge_waiting(whole)
            if job.get("part") and job["done"]:
                self.check_part(job, p)
            self.tidy(job["commit"])
            return
        job["tries"] = 0 if asked or job["done"] > before else job.get("tries", 0) + 1
        if job["tries"] >= TRIES:
            self.close(job, "failed", f"stopped {TRIES} times without getting anywhere: "
                       + (tail[-1] if tail else "no output"))
            return
        job["status"] = "queued"
        self.store.save_state(job)
        self.say(f"{job['id']} at {job['done']}/{job['units']}, goes on later")

    def judge_waiting(self, job: dict) -> None:
        """Its verdicts for the evals that finished before this one, their baseline, did."""
        for name, f in self.store.conf["fighter"].items():
            if not is_fighter(job, f):
                continue
            for j in self.store.wholes():
                if j["status"] == "done" and not j.get("lane") and name in j["against"] \
                        and self.store.kind(j["protocol"]) == self.store.kind(job["protocol"]) \
                        and self.store.conf["protocol"][j["protocol"]]["measure"] != "trial" \
                        and name not in self.store.verdicts(j["id"]):
                    self.judge(j, self.protocol(j))
                    if name in self.store.verdicts(j["id"]):
                        self.act(j)

    def rivals(self, job: dict) -> list[str]:
        """Who it is compared with: the default fighter of today first, since another one may
        have become that while it played, then those it was added against."""
        conf = self.store.conf
        if self.store.conf["protocol"][job["protocol"]].get("versus") \
                or conf["protocol"][job["protocol"]].get("same_as") or not job["against"]:
            return job["against"]
        return [a for a in dict.fromkeys([to_beat(conf)[0], *job["against"]])
                if a in conf["fighter"] and not is_fighter(job, conf["fighter"][a])] \
            if conf.get("against") else job["against"]

    def judge(self, job: dict, p: dict) -> None:
        store = self.store.as_played(job)       # also long after, or while another job plays
        p = job.get("as_started") or p
        if p["measure"] == "trial":
            return self.judge_trial(job, p)
        cand = [self.store.root / d for d in job["results"]]
        out, text = {}, [f"# {p['title']}: {job['name']}", ""]
        if job.get("beside"):
            text += ["Played while another game was open too (TASKS V10: whether that changes "
                     "results isn't checked yet).", ""]
        limit = max((float(x) for n, x in p.get("looks", []) if n <= job["done"]), default=V.ALPHA)
        for name in self.rivals(job):
            base = store.baseline(name, job, partial=bool(job.get("early")))
            if not base:
                continue
            try:
                # The looks are planned for the first baseline; others get the plain limit.
                v = V.judge(p["measure"], base, cand, limit if not out else V.ALPHA,
                            **self.how(p))
            except (ValueError, SystemExit, OSError) as e:
                self.say(f"{job['id']}: no verdict against {name}: {e}")
                out[name] = {"call": "none", "text": f"Couldn't compare: {e}", "lines": []}
                continue
            out[name] = v.to_json()
            text += [V.markdown(f"Against {name}", v), ""]
            self.say(f"{job['id']} against {name}: {v.text}")
        if out:
            self.write_verdict(job, out, text)

    def write_verdict(self, job: dict, out: dict, text: list[str]) -> None:
        write_json(self.store.home / "verdicts" / f"{job['id']}.json", out)
        (self.store.home / "verdicts" / f"{job['id']}.md").write_text(
            "\n".join(text), encoding="utf-8")

    def judge_trial(self, job: dict, p: dict) -> None:
        """Whether anything is broken, before the long evals start."""
        found = self.problems(job, p)
        said = " ".join(x.text for x in found) or \
            f"No problem found in {job['done']} {p['unit']}."
        self.write_verdict(job, {"trial": {
            "call": "worse" if found else "unclear", "text": said, "lines": [],
            "note": "checks of eval/trial.py"}}, [f"# {p['title']}: {job['name']}", "", said])
        self.say(f"{job['id']}: {said}")

    def problems(self, job: dict, p: dict) -> list:
        """What eval/trial.py finds in a job's runs."""
        from eval import trial
        try:
            from tools.mod_release import mod_version
            mod = mod_version(job["commit"], self.store.root)
        except (OSError, ValueError, subprocess.SubprocessError):
            mod = None
        return trial.check([self.store.root / d for d in job["results"]],
                           abilities=p.get("abilities", True), mod_version=mod)

    def check_part(self, job: dict, p: dict) -> None:
        """The trial's checks again on each part of a long eval: three runs miss what goes wrong
        in one run of thirty. It only tells. Left out: what a few of 25 runs do anyway."""
        found = [x for x in self.problems(job, p)
                 if x.key not in ("long_stay", "stalled", "cleared_stuck", "outcome")]
        if found:
            said = " ".join(x.text for x in found)
            self.say(f"{job['id']}: {said}")
            self.store.tell(f"Something looks wrong in {job['id']}: {said} The eval goes on; "
                            "remove it if that spoils its result.", decide=True)

    # ------------------------------------------------------------ what follows from a verdict

    def act(self, job: dict) -> None:
        """The rules that need nobody ([adopt] in protocols.toml), and what the user should
        hear. The steps of a plan follow by themselves: see `ready`."""
        verdicts, conf = self.store.verdicts(job["id"]), self.store.conf
        p, rule = conf["protocol"][job["protocol"]], conf.get("adopt")
        if p["measure"] == "trial":
            if verdicts.get("trial", {}).get("call") == "worse":
                self.store.tell(f"The trial of {job['name']} found a problem, so the evals after "
                                f"it are off: {verdicts['trial']['text']}", decide=True)
            return
        if p.get("same_as") and verdicts:
            v = next(iter(verdicts.values()))
            self.store.tell(f"Release {job['commit']} against the one before, with "
                            f"{job['name']}: {v['text']}", decide=v["call"] == "worse")
            return
        first = to_beat(conf)[0]
        if not rule or job["protocol"] != rule["protocol"] or first not in verdicts \
                or is_fighter(job, default(conf)) or job.get("head"):
            return
        v = verdicts[first]
        worse = [n for n, x in verdicts.items() if x["call"] == "worse"]
        if v["call"] == "better" and not worse:
            try:
                self.adopt(job, v["text"])
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                self.store.tell(f"{job['name']} is clearly better than {first}, but couldn't be "
                                f"made the default: {e}", decide=True)
            return
        m = v.get("main") or {}
        ahead = bool(m) and m["diff"] * (m["better"] or 1) > 0
        close = v["call"] == "better" or v["call"] == "unclear" and ahead \
            and m["p"] < rule.get("close", 0)
        than = f" But worse than {' and '.join(worse)}." if worse and v["call"] == "better" else ""
        self.store.tell(
            f"{job['name']} against {first}: {v['text']}{than} " + (
                "A close call, so it's yours: `python -m eval.evalq default "
                f"{Path(job['policy']).parent.as_posix()}` adopts it." if close
                else f"{first} stays the default."), decide=close)

    def adopt(self, job: dict, why: str) -> None:
        """A clear winner becomes the default. Its runs are the baseline from now on, so what an
        early stop left out is played after all."""
        with self.store.lock:
            new, old = make_default(self.store, job["policy"], job["options"], why)
            if job.get("early"):
                for j in self.store.parts(job.get("group", "")) or [job]:
                    j.pop("early", None)             # or its other parts stop again
                    if j["done"] < j["units"] and j["status"] not in OPEN:
                        j.pop("ended", None)
                        j |= {"status": "queued", "reason": "", "filling": True}
                    self.store.save_state(j)
            if news := self.store.reload():
                self.say(news)
        self.store.tell(f"{new} is the new default fighter. {why} `python -m eval.evalq default "
                        f"{old}` takes it back.")

    def tidy(self, commit: str) -> None:
        """Remove a frozen copy no waiting job needs. (git refuses if a file in it changed.)"""
        path = self.store.home / "code" / commit
        with self.store.lock:
            if path.exists() and not any(j["commit"] == commit and j["status"] in OPEN
                                         for j in self.store.jobs()):
                try:
                    git("worktree", "remove", str(path), cwd=self.store.root)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
                    self.say(f"couldn't remove {path}: {getattr(e, 'stderr', e)}")


def run_all(store: Store) -> None:
    """The runner: one player per game. Returns when game 1's does."""
    players = [Runner(store, game=n) for n in games.PORTS]
    for r in players:
        r.peers = [x for x in players if x is not r]
    players[0].recover()                    # before the others may start a job

    def keep_going(r: Runner) -> None:
        while True:
            try:
                r.run()
            except Exception as e:          # one game's trouble doesn't end the others' evals
                r.say(f"stopped, trying again in a minute: {e!r}")
                time.sleep(60)
    for r in players[1:]:
        threading.Thread(target=keep_going, args=(r,), daemon=True).start()
    from eval import gpu  # it uses this module
    lane = gpu.Gpu(store, store.root)
    threading.Thread(target=gpu.run, args=(lane,), daemon=True).start()
    try:
        players[0].run()
    finally:
        for r in players[1:]:
            r.beat("stopped", force=True)
        lane.beat("stopped")


def commit_file(root: Path, paths: list[str], message: str) -> None:
    """Just these files, whatever else other sessions have changed or staged."""
    git("add", "--", *paths, cwd=root)
    git("commit", "-m", message, "--", *paths, cwd=root)


def make_default(store: Store, policy: str, options: list[str], why: str) -> tuple[str, str]:
    """Writes and commits fighters.toml. (new id, old id)"""
    file = store.root / "eval" / "fighters.toml"
    before = file.read_text(encoding="utf-8")
    new, old = F.set_default(policy, options, f"{time.strftime('%Y-%m-%d')}: {why}", file)
    try:
        commit_file(store.root, ["eval/fighters.toml"],
                    f"Default fighter: {new} (before: {old})\n\n{why}")
    except subprocess.CalledProcessError as e:
        file.write_text(before, encoding="utf-8", newline="\n")
        raise ValueError(f"git: {(e.stderr or e.stdout or '').strip()[:200]}") from None
    return new, old


def choose_default(store: Store, which: str) -> tuple[str, str]:
    """By hand: a fighter's id, or a run."""
    f = store.conf["fighter"].get(which)
    if f is None:
        path = store.root / which
        if path.is_dir():
            path = path / "best.npz"
        if not path.is_file():
            raise ValueError(f"no fighter or policy {which}")
        f = {"policy": path.resolve().relative_to(store.root.resolve()).as_posix()}
    out = make_default(store, f["policy"], f.get("options", []), "chosen by the user")
    store.tell(f"{out[0]} is the default fighter now, chosen by hand (before: {out[1]}).")
    return out


def bot_changes(store: Store) -> tuple[int, float]:
    """Commits to the bot since the last release (or the last `since`), and for how many days
    the oldest has waited."""
    found = store.conf.get("releases") or [
        s for p in store.conf["protocol"].values() for s in _list(p.get("since"))
        if s != "release"][-1:]
    if not found:
        return 0, 0.0
    if time.time() - store.counted[0] > 60:              # the page asks every two seconds
        try:
            times = [int(x) for x in git("log", "--no-merges", "--format=%ct",
                                         f"{found[-1]}..HEAD", "--", *BOT,
                                         cwd=store.root).split()]
        except (OSError, ValueError, subprocess.SubprocessError):
            times = []
        store.counted = (time.time(), times)
    times = store.counted[1]
    return len(times), (time.time() - min(times)) / 86400 if times else 0.0


def cut(store: Store, test: bool = True, check: bool = True) -> tuple[str, list[dict]]:
    """HEAD becomes the next release of the bot: tests, its mod installed, its check queued."""
    from tools import mod_release
    playing = [j["id"] for j in store.jobs() if j["status"] in OPEN and not j.get("lane")]
    if playing:
        raise ValueError(f"the games still have work on the release before ({playing[0]}"
                         f"{f' and {len(playing) - 1} more' if playing[1:] else ''}): let it "
                         "finish or remove it. All games load the same mod")
    dirty = git("status", "--porcelain", "--untracked-files=no", "--", *BOT, "eval",
                cwd=store.root)
    if dirty:
        raise ValueError("uncommitted changes to the bot or the evals: commit them first")
    store.counted = (0.0, [])
    changes, _ = bot_changes(store)
    if not changes:
        raise ValueError("nothing in the bot has changed since the last release")
    if test and subprocess.run([sys.executable, "-m", "pytest", "-q", "-x"], cwd=store.root,
                               stdin=subprocess.DEVNULL).returncode:
        raise ValueError("the tests fail")
    commit = git("rev-parse", "--short", "HEAD", cwd=store.root)
    mod = mod_release.install(commit, store.root)
    rid = F.add_release(commit, time.strftime("%Y-%m-%d"), mod["mod_version"], changes,
                        store.root / "eval" / "releases.toml")
    commit_file(store.root, ["eval/releases.toml"],
                f"Release {rid} of the bot: {commit}, mod {mod['mod_version']}")
    store.counted = (0.0, [])
    if news := store.reload():
        print(news)
    return rid, store.add("check-release", "default") if check else []


def judge_again(store: Store, jid: str) -> dict:
    """Recompute a finished job's verdicts, e.g. now that another baseline has been played."""
    job = store.whole(store.job(jid))
    if job.get("lane"):
        raise ValueError("a sim comparison isn't judged again: add a new one")
    if job["status"] != "done":
        raise ValueError("it hasn't finished")
    r = Runner(store)
    r.judge(job, r.protocol(job))
    return store.verdicts(job["id"])


def end_orphan(pid: int, home: Path) -> None:
    """End an eval whose runner died, if that process id still is one of ours."""
    if sys.platform != "win32":
        return
    q = f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", q], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    if str(home / "code").lower() in r.stdout.lower() and "eval.run_" in r.stdout:
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True)


def start_runner(home: Path = HOME) -> None:
    """In the background, apart from this process: it keeps going when the terminal or the
    dashboard closes."""
    home.mkdir(parents=True, exist_ok=True)
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    with open(home / "runner.log", "a", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, "-u", "-m", "eval.evalq", "run"], cwd=ROOT,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=flags,
                         start_new_session=sys.platform != "win32")


# --------------------------------------------------------------------------- overview, CLI

def minutes_left(job: dict, protocol: dict) -> float:
    """From this job's own pace once it has one, else the protocol's estimate."""
    each = 60 * protocol["minutes"] / protocol["units"]
    if job["done"] >= 3:
        each = job["seconds"] / job["done"]
    return max(job["units"] - job["done"], 0) * each / 60


TRAINING = {"title": "Training", "unit": "million steps", "minutes": 300, "units": 1}


def overview(store: Store) -> dict:
    """Everything the page shows."""
    runner, settings = store.runner(), store.settings()
    each = [{"game": n, "port": games.PORTS[n], "slot": games.SLOTS[n],
             "runner": store.runner(n), "settings": store.settings(n)} for n in games.PORTS]
    # When each game that's playing along is free next.
    free = {g["game"]: time.time() for g in each if g["game"] == 1 or (
        g["runner"]["alive"] and g["runner"].get("state") not in ("closed", "waiting", "paused"))}
    gpu = read_json(store.home / "runner-gpu.json", {})
    gpu["alive"] = bool(gpu) and time.time() - gpu.get("time", 0) < ALIVE_S \
        and gpu.get("state") != "stopped"
    every, jobs, ends, done = store.jobs(), [], {}, set()
    for j in every:
        p = store.conf["protocol"].get(j["protocol"], TRAINING if j.get("lane") else None)
        if p is None:
            continue
        whole = store.whole(j, every)
        if whole["status"] not in OPEN and whole is not j:     # one line for all its parts
            if whole["id"] in done:
                continue
            done.add(whole["id"])
            j = whole
        title = p["title"] + (f" (part {j['part']} of {whole['parts']})" if j.get("part") else "")
        j |= {"title": title, "unit": p["unit"], "verdicts": store.verdicts(j["id"]),
              "blocked": {**runner.get("blocked", {}), **gpu.get("blocked", {})}.get(j["id"], "")}
        if j["status"] in OPEN and j.get("lane"):
            hours = j.get("recipe", {}).get("hours")
            j["minutes_left"] = p["minutes"] if hours is None else \
                60 * float(hours) * (1 - j["done"] / max(j["units"], 1))
        elif j["status"] in OPEN:
            j["minutes_left"] = minutes_left(j, p)
            if not j["hold"]:
                n = j["game"] if j["status"] == "running" and j.get("game") in free \
                    else min(free, key=free.get)
                j["eta"] = max(free[n], ends.get(j["after"], 0)) + 60 * j["minutes_left"]
                free[n] = ends[j["id"]] = j["eta"]
        jobs.append(j)
    waiting, days = bot_changes(store)
    return {"runner": runner, "settings": settings, "games": each, "jobs": jobs, "gpu": gpu,
            "against": to_beat(store.conf), "news": store.news(20),
            "release": {"last": (store.conf.get("releases") or [""])[-1], "changes": waiting,
                        "days": days, "due": waiting > 0 and days >= RELEASE_DAYS},
            "protocols": list(store.conf["protocol"].values()),
            "plans": list(store.conf["plan"].values()),
            "fighters": [{"id": f["id"], "policy": f["policy"],
                          "has": [p for p in store.conf["protocol"] if store.results(f["id"], p)]}
                         for f in store.conf["fighter"].values()]}


def text_overview(store: Store, every: bool = False) -> str:
    """`every`: also the jobs that ended before the last SHOWN."""
    o = overview(store)
    r, s = o["runner"], o["settings"]
    state = r.get("state", "-") if r["alive"] else \
        "not running (start it: python -m eval.evalq start)"
    lines = [f"runner: {state}"
             + (" | the game is yours (`resume` hands it back)" if s["paused"] else "")]
    if r["alive"] and r.get("needs_you"):
        lines.append(f"NEEDS YOU: {r['needs_you']}")
    for g in o["games"][1:]:
        r2 = g["runner"]
        if g["game"] > 2 and (not r2["alive"] or r2.get("state") == "closed"):
            continue                        # most of the time: not worth a line each
        if r["alive"]:
            say = {"closed": "closed (scripts/launch_game.ps1 opens it)", "waiting": "open",
                   "paused": f"yours (`resume --game {g['game']}` hands it back)"}
            lines.append(f"game {g['game']}: " + (say.get(r2.get("state"), r2.get("state", "-"))
                                                  if r2["alive"] else "not looked after"))
            if r2["alive"] and r2.get("needs_you"):
                lines.append(f"NEEDS YOU: {r2['needs_you']}")
    if o["gpu"].get("alive") and o["gpu"].get("state") not in (None, "idle"):
        lines.append(f"gpu: {o['gpu']['state']} {o['gpu'].get('status', '')}".rstrip())
        if o["gpu"].get("needs_you"):
            lines.append(f"NEEDS YOU: {o['gpu']['needs_you']}")
    beat = o["against"]
    lines.append(f"default fighter: {beat[0]} ({store.conf['fighter'][beat[0]]['policy']})"
                 + (f", compared with {' and '.join(beat[1:])}" if beat[1:] else ""))
    rel = o["release"]
    lines.append(f"bot: {'release ' + rel['last'] if rel['last'] else 'no release yet'}, "
                 f"{rel['changes']} commits to it since"
                 + (f", the oldest {rel['days']:.0f} days ago: `cut` a new one" if rel["due"]
                    else ""))
    lines += [f"{'YOURS TO DECIDE' if n['decide'] else 'news'} "
              f"{time.strftime('%m-%d %H:%M', time.localtime(n['time']))}: {n['text']}"
              for n in o["news"][-5:]]
    ended = [j["id"] for j in sorted(o["jobs"], key=lambda j: j.get("ended", 0))
             if j["status"] not in OPEN]
    old = set() if every else set(ended[:-SHOWN])
    if old:
        lines.append(f"  ({len(old)} older jobs: `status --all`)")
    for j in o["jobs"]:
        if j["id"] in old:
            continue
        more = j.get("reason") or j["blocked"] or ("on hold" if j["hold"] else "")
        if j["status"] in OPEN:
            more = f"about {j['minutes_left'] / 60:.1f} h left" + (f"; {more}" if more else "")
            if j["status"] == "running" and not j.get("lane") and j.get("game", 1) != 1:
                more = f"game {j['game']}; {more}"
        lines.append(f"  {j['status']:8} {j['id']}  {j['done']}/{j['units']} {j['unit']}"
                     + (f"  ({more})" if more else ""))
        lines += [f"           against {n}: {v['text']}" for n, v in j["verdicts"].items()]
    return "\n".join(lines)


def what_help(conf: dict) -> str:
    """Everything `add` takes, as eval/protocols.toml has it."""
    return ", ".join([*conf["protocol"], *(f"{i} ({' + '.join(p['steps'])})"
                                           for i, p in conf["plan"].items())])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Queue of standard evals (eval/protocols.toml)")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("add", help="queue a protocol or a plan for a policy")
    a.add_argument("what", help=what_help(protocols()))
    a.add_argument("policy", help="runs/<run>[/best.npz], a fighter's id (v25) or `default`")
    a.add_argument("--beams", action="store_true")
    a.add_argument("--standoff", action="store_true")
    a.add_argument("--release", action="store_true")
    a.add_argument("--shield", action="store_true")
    a.add_argument("--against", nargs="*", help="fighters to compare with (default: all)")
    a.add_argument("--units", type=int, help="play another amount than the protocol says")
    a.add_argument("--head", action="store_true",
                   help="play today's code, not the latest release (results compare with nothing)")
    sub.add_parser("status").add_argument("--all", action="store_true", help="all ended jobs, too")
    c = sub.add_parser("cut", help="make HEAD the next release of the bot and queue its check")
    c.add_argument("--no-tests", action="store_true", help="when they have just passed")
    c.add_argument("--no-check", action="store_true", help="don't queue the runs that check it")
    sub.add_parser("default", help="make this the default fighter").add_argument(
        "fighter", help="an id of fighters.toml, or runs/<run>")
    sub.add_parser("train", help="the training recipes, and what each waits for")
    sub.add_parser("run", help="the runner, in this terminal")
    sub.add_parser("start", help="the runner, in the background")
    w = sub.add_parser("watch", help="wait until something happened, say it and end")
    w.add_argument("--once", action="store_true", help="the news so far, without waiting")
    g = sub.add_parser("give", help="the game is yours after the current run")
    g.add_argument("--now", action="store_true", help="right away: the current run is lost")
    back = sub.add_parser("resume", help="hand the game back to the queue")
    for x in (g, back):
        x.add_argument("--game", type=int, choices=list(games.PORTS),
                       help="just this one of the open games (default: all)")
    for name in ("up", "down", "hold", "release", "remove", "judge"):
        sub.add_parser(name).add_argument("job")
    args = ap.parse_args(argv)
    store = Store()
    try:
        if args.cmd == "add":
            for j in store.add(args.what, args.policy, [o for o in OPTIONS if getattr(args, o)],
                               args.against, args.units, args.head):
                print(f"queued {j['id']} (code {j['commit']})")
            if args.head and (dirty := uncommitted()):
                print(f"NOTE: it plays the last commit, without the edits in {', '.join(dirty)}")
        elif args.cmd == "run":
            lock = socket.socket()
            if sys.platform == "win32":
                lock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                lock.bind(("127.0.0.1", LOCK_PORT))
            except OSError:
                raise SystemExit("a runner is already going") from None
            try:
                run_all(store)
            except KeyboardInterrupt:
                pass
        elif args.cmd == "start":
            if store.runner()["alive"]:
                raise SystemExit("a runner is already going")
            start_runner()
            print(f"runner started; its log: {HOME / 'runner.log'}")
        elif args.cmd == "watch":
            from eval.watch import watch
            watch(store, args.once)
        elif args.cmd == "give":
            store.give(args.now, args.game)
        elif args.cmd == "resume":
            store.resume(args.game)
        elif args.cmd in ("up", "down"):
            store.move(args.job, -1 if args.cmd == "up" else 1)
        elif args.cmd in ("hold", "release"):
            store.edit(args.job, hold=args.cmd == "hold")
        elif args.cmd == "judge":
            judge_again(store, args.job)
        elif args.cmd == "remove":
            store.remove(args.job)
        elif args.cmd == "default":
            new, old = choose_default(store, args.fighter)
            store.reload()
            print(f"{new} is the default now (before: {old}); eval/fighters.toml is committed")
        elif args.cmd == "cut":
            rid, jobs = cut(store, not args.no_tests, not args.no_check)
            print(f"{rid}: queued {len(jobs)} jobs. Load its mod in each open game: "
                  "`luamod isaac_agent` in the console, or restart the game")
        elif args.cmd == "train":
            from eval import gpu
            print(gpu.text(store))
            return
    except (ValueError, KeyError) as e:
        raise SystemExit(f"{args.cmd}: {e}") from None
    if args.cmd not in ("run", "start", "watch"):
        print(text_overview(store, getattr(args, "all", False)))


if __name__ == "__main__":
    main()
