"""The queue's GPU lane: training runs and sim comparisons as jobs, played beside the games.

A job is one of the queue's JSON files with `lane = "gpu"`. `kind = "train"` runs a recipe the
user approved (train/recipes.toml) with `train.ppo` in WSL; `kind = "sim"` compares policies
with `train.sim_eval`. The runner calls `Gpu.turn` again and again, as it does for a game.

A training run can outlive the runner, and die without it (crash, laptop shut down). So what was
launched is noted in data/evalq/gpu/<job>.json before it starts: a restarted runner goes on
watching that run, and a run that died is continued from its last checkpoint under a new name.
No JAX here: this is Windows code.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

import numpy as np

from eval.evalq import OPEN, ROOT, Store, git, read_json, write_json

RECIPES = ROOT / "train" / "recipes.toml"
BATCH = {"min_changes": 3, "max_wait_days": 3}
PYTHON = "~/.venvs/tboi-agent/bin/python"       # WSL's; unquoted so that ~ expands
DISTRO = "Ubuntu"
SEGMENTS = 3                   # a training run and at most two continuations
TRIES = 2                      # of a sim comparison, or of starting anything
ENOUGH = 1_000_000             # steps: a run that died with less than this left is finished
ROOMS, SEQUENCE = 1024, 8        # sim rooms (and runs of SEQUENCE rooms) per policy
MARGIN = {"rooms_cleared": 0.25, "clear_rate": 0.03}
# What Store.save_state keeps, and what only this lane adds (`policy`, `units`).
STATE_KEYS = ("status", "done", "units", "results", "seconds", "started", "ended", "reason",
              "tries", "policy")


# --------------------------------------------------------------------------- recipes

def recipes(path: Path = RECIPES) -> dict:
    """{"batch": {...}, "recipe": {id: ...}}, checked. Dates become text: a job is JSON."""
    with open(path, "rb") as f:
        c = tomllib.load(f)
    conf = {"batch": BATCH | c.get("batch", {}), "recipe": c.get("recipe", [])}
    validate(conf)
    return {"batch": conf["batch"],
            "recipe": {r["id"]: _plain(r) for r in conf["recipe"]}}


def _plain(x):
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_plain(v) for v in x]
    return x.isoformat() if isinstance(x, dt.date) else x


def validate(conf: dict) -> None:
    """Raises ValueError on a file the lane can't go by."""
    for k in BATCH:
        if not isinstance(conf["batch"].get(k), int):
            raise ValueError(f"[batch] {k} must be a whole number")
    seen: set[str] = set()
    for r in conf["recipe"]:
        if missing := [k for k in ("id", "name", "changes") if k not in r]:
            raise ValueError(f"recipe {r.get('id', '?')} has no {', '.join(missing)}")
        who = f"recipe {r['id']}"
        for key in (f"id {r['id']}", f"name {r['name']}"):
            if key in seen:
                raise ValueError(f"two recipes with {key}")
            seen.add(key)
        if not re.fullmatch(r"[\w.-]+", r["name"]):
            raise ValueError(f"{who}: the name is a folder under runs/")
        if not all(isinstance(c, dict) and c.get("what") and _date(c.get("since"))
                   for c in r["changes"]):
            raise ValueError(f"{who}: each change needs `what` and a date `since`")
        if "approved" in r and not _date(r["approved"]):
            raise ValueError(f"{who}: `approved` is the date of the user's yes")
        for s in r.get("set", []):
            key, eq, _ = str(s).partition("=")
            if not eq or key in ("ppo.init", "out.root"):
                raise ValueError(f"{who}: can't `set` {s!r}")


def _date(x) -> dt.date | None:
    if isinstance(x, dt.date):
        return x
    try:
        return dt.date.fromisoformat(x)
    except (TypeError, ValueError):
        return None


def due(recipe: dict, batch: dict, today: dt.date | None = None, root: Path = ROOT) -> str:
    """Why this recipe may not start yet, in plain words. Empty: it may."""
    today = today or dt.date.today()
    if not _date(recipe.get("approved")):
        return "not approved by the user yet"
    if (root / "runs" / recipe["name"]).exists():
        return f"runs/{recipe['name']} exists already"
    since = [_date(c["since"]) for c in recipe.get("changes", [])]
    if not since:
        return "it lists no changes"
    waited = (today - min(since)).days
    if len(since) < batch["min_changes"] and waited < batch["max_wait_days"]:
        return (f"{len(since)} of {batch['min_changes']} changes, and the oldest has waited "
                f"{waited} of {batch['max_wait_days']} days")
    return ""


# --------------------------------------------------------------------------- files and WSL

def wsl_path(path: Path | str) -> str:
    """C:\\a\\b -> /mnt/c/a/b."""
    p = Path(path).resolve()
    if p.drive.endswith(":"):
        return f"/mnt/{p.drive[0].lower()}{p.as_posix()[2:]}"
    return p.as_posix()


def regex(text: str) -> str:
    return re.sub(r"([.+*?^$()\[\]{}|\\])", r"\\\1", text)


def saved_steps(run: Path) -> tuple[Path | None, int]:
    """The last checkpoint that can be read, and the steps it was saved at."""
    for name in ("policy.npz", "best.npz"):           # a shutdown can cut one off mid-write
        try:
            with np.load(run / name) as z:
                return run / name, int(json.loads(str(z["descriptor"]))["meta"]["steps"])
        except Exception:                              # zipfile, zlib, key, JSON, ...
            continue
    return None, 0


def metric_steps(run: Path) -> int:
    try:
        lines = (run / "metrics.jsonl").read_text(encoding="utf-8").splitlines()
        return next((json.loads(x)["steps"] for x in reversed(lines) if x.endswith("}")), 0)
    except (OSError, ValueError, KeyError):
        return 0


def finished(run: Path) -> bool:
    """train.ppo writes summary.md last, config.json first."""
    try:
        return (run / "summary.md").stat().st_mtime >= (run / "config.json").stat().st_mtime
    except OSError:
        return False


def ppo_config(run: Path) -> dict:
    return (read_json(run / "config.json") or {}).get("ppo", {})


def total_steps(recipe: dict, code: Path) -> int:
    """What the recipe will train for: its `set`, else its config file's."""
    for s in reversed(recipe.get("set", [])):
        key, _, value = s.partition("=")
        if key == "ppo.total_steps":
            return int(float(value.replace("_", "")))
    with open(code / recipe.get("config", "train/configs/ppo.toml"), "rb") as f:
        return int(tomllib.load(f)["ppo"]["total_steps"])


def launch_wsl(script: Path) -> subprocess.Popen:
    """The script sends its own output to the job's log, so it survives the runner."""
    return subprocess.Popen(["wsl", "-d", DISTRO, "-e", "bash", wsl_path(script)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# --------------------------------------------------------------------------- the lane

class Gpu:
    """One GPU job at a time. `on_trained(job)` is called once for each run that finished."""

    def __init__(self, store: Store, root: Path = ROOT,
                 launch: Callable[[Path], object] | None = None, poll: float = 5.0) -> None:
        self.store, self.root, self.poll = store, Path(root), poll
        self.launch = launch or launch_wsl
        self.on_trained: Callable[[dict], None] = lambda job: None
        self.folder = store.home / "gpu"
        self.needs_you = ""

    def say(self, text: str) -> None:
        print(f"{time.strftime('%m-%d %H:%M:%S')} [gpu] {text}", flush=True)

    def beat(self, state: str, job: dict | None = None, status: str = "", **more) -> None:
        write_json(self.store.home / "runner-gpu.json",
                   {"time": time.time(), "pid": os.getpid(), "state": state,
                    "job": job["id"] if job else "", "needs_you": self.needs_you,
                    "status": status, **more})

    # ------------------------------------------------------------ what was launched

    def jobs(self) -> list[dict]:
        return [j for j in self.store.jobs() if j.get("lane") == "gpu"]

    def record(self, job: dict) -> dict:
        return read_json(self.folder / f"{job['id']}.json", {"segments": []})

    def note(self, job: dict, record: dict) -> None:
        write_json(self.folder / f"{job['id']}.json", record)

    def launched(self, job: dict) -> dict | None:
        """The launch that hasn't been settled yet, if there is one."""
        segments = self.record(job)["segments"]
        return segments[-1] if segments and segments[-1]["open"] else None

    def save(self, job: dict) -> None:
        write_json(self.store.home / "state" / f"{job['id']}.json",
                   {k: job[k] for k in STATE_KEYS if k in job})

    def close(self, job: dict, status: str, reason: str = "") -> None:
        job |= {"status": status, "reason": reason, "ended": time.time()}
        self.save(job)
        self.say(f"{job['id']} {status}{': ' + reason if reason else ''}")

    def alive(self, pattern: str) -> bool | None:
        """Is such a process running in WSL? None: couldn't ask."""
        try:
            r = subprocess.run(["wsl", "-d", DISTRO, "-e", "pgrep", "-f", pattern],
                               capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            return None
        return {0: True, 1: False}.get(r.returncode)

    def pattern(self, job: dict, segment: dict) -> str:
        # The brackets keep a pattern from matching the command that carries it.
        if job["kind"] == "train":
            return rf"[t]rain\.ppo --name {regex(segment['name'])}( |$)"
        return rf"[g]pu/{regex(job['id'])}\.(sh|rooms\.json|sequences\.json)"

    # ------------------------------------------------------------ the loop

    def recover(self) -> None:
        """After a runner restart. What was launched is watched again by `turn`, which first
        looks whether it still runs: nothing is started twice."""
        for job in self.jobs():
            if job["status"] in OPEN and (segment := self.launched(job)):
                job["status"] = "running"
                self.save(job)
                there = self.alive(self.pattern(job, segment))
                self.say(f"{job['id']}: {segment['name']} was launched before the restart and "
                         + {True: "is still running", False: "isn't running any more",
                            None: "may still be running (couldn't ask WSL)"}[there])

    def turn(self) -> bool:
        """Do one thing if there is one; False: idle. Blocks while a job runs."""
        jobs = self.jobs()
        for job in jobs:          # finished, but the runner stopped before the hook ran
            record = self.record(job)
            if job["kind"] == "train" and job["status"] == "done" and not record.get("hooked"):
                self.hook(job)
                return True
        for job in jobs:
            if job["status"] in OPEN and self.launched(job):
                self.follow(job, None)
                return True
        if self.store.settings()["paused"]:
            self.needs_you = ""
            self.beat("paused")
            return False
        blocked: dict[str, str] = {}
        for job in jobs:
            if job["status"] != "queued" or job.get("hold"):
                continue
            before = next((j for j in self.store.jobs() if j["id"] == job.get("after")), None)
            if before and before["status"] in OPEN:
                blocked[job["id"]] = f"waits for {before['id']}"
            elif before and before["status"] in ("failed", "skipped"):
                self.close(job, "skipped", f"the step before it {before['status']}")
                return True
            elif why := self.not_due(job):
                blocked[job["id"]] = why
            else:
                self.start(job, before)
                return True
        self.beat("idle", blocked=blocked)
        return False

    def not_due(self, job: dict) -> str:
        if job["kind"] != "train" or self.record(job)["segments"]:
            return ""                                   # started once: it goes on
        try:
            batch = recipes(self.root / "train" / "recipes.toml")["batch"]
        except (OSError, ValueError):
            batch = BATCH
        return due(job["recipe"], batch, root=self.root)

    def code(self, commit: str) -> Path:
        """A frozen copy of the repo at this commit, the same one the games' jobs use."""
        path = self.store.home / "code" / commit
        with self.store.lock:
            if not path.exists():
                git("worktree", "add", "--detach", str(path), commit, cwd=self.root)
        return path

    def script(self, job: dict, code: Path, command: str, extra_env: str = "") -> Path:
        log = shlex.quote(wsl_path(self.store.home / f"{job['id']}.log"))
        root = shlex.quote(wsl_path(code))
        text = (f"cd {root} || exit 1\n"
                f"export PYTHONPATH={root} PYTHONUNBUFFERED=1 "
                f"TBOI_REV={shlex.quote(job['commit'])}{extra_env}\n"
                f"{{ {command}\n}} >> {log} 2>&1\n")
        path = self.folder / f"{job['id']}.sh"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))           # bytes: bash wants LF
        return path

    def start(self, job: dict, before: dict | None) -> None:
        record = self.record(job)
        try:
            code = self.code(job["commit"])
            make = self.training if job["kind"] == "train" else self.comparison
            segment, script = make(job, record, code, before)
            record["segments"].append(segment | {"open": True})
            self.note(job, record)                       # first: never two of the same
            proc = self.launch(script)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            if record["segments"] and record["segments"][-1]["open"]:
                record["segments"].pop()
                self.note(job, record)
            job["tries"] = job.get("tries", 0) + 1
            why = f"couldn't start: {getattr(e, 'stderr', None) or e}"
            if job["tries"] >= TRIES or isinstance(e, ValueError | KeyError):
                self.close(job, "failed", why)
            else:
                self.save(job)
                self.say(f"{job['id']} {why}")
            return
        job |= {"status": "running", "reason": "", "started": job.get("started") or time.time()}
        self.save(job)
        self.say(f"{job['id']}: {segment['name']} started")
        self.follow(job, proc)

    def follow(self, job: dict, proc) -> None:
        """Watch what was launched until it has ended, then settle it."""
        segment = self.launched(job)
        job["status"] = "running"
        spent, t0 = job["seconds"], time.time()
        while True:
            if proc is None or proc.poll() is not None:
                if job["kind"] == "train" and finished(self.root / "runs" / segment["name"]):
                    break
                there = self.alive(self.pattern(job, segment))   # wsl.exe may die before it
                if there is False:
                    break
                proc = None
                self.needs_you = "" if there else \
                    f"Can't ask WSL whether {segment['name']} still runs."
            self.progress(job, segment)
            job["seconds"] = spent + time.time() - t0
            self.save(job)
            self.beat("running", job, f"{segment['name']}: {job['done']}/{job.get('units', '?')}"
                      + (" M steps" if job["kind"] == "train" else ""))
            time.sleep(self.poll)
        self.needs_you = ""
        job["seconds"] = spent + time.time() - t0
        record = self.record(job)
        record["segments"][-1]["open"] = False
        if job["kind"] == "train":
            self.settle_training(job, record)
        else:
            self.settle_comparison(job, record)

    def progress(self, job: dict, segment: dict) -> None:
        if job["kind"] == "train":
            run = self.root / "runs" / segment["name"]
            steps = metric_steps(run) if (run / "config.json").exists() else 0
            total = ppo_config(run).get("total_steps", segment["steps"])
            job["done"] = round((segment["before"] + steps) / 1e6)
            job["units"] = round((segment["before"] + total) / 1e6)
        else:
            job["done"] = sum(p.exists() for p in self.outputs(job))
            job["units"] = 2

    def log_tail(self, job: dict) -> str:
        try:
            with open(self.store.home / f"{job['id']}.log", "rb") as f:
                f.seek(max(f.seek(0, os.SEEK_END) - 2000, 0))
                lines = f.read().decode("utf-8", "replace").split()
        except OSError:
            return "no output"
        return " ".join(lines[-30:]) or "no output"

    # ------------------------------------------------------------ training

    def init_path(self, init: str) -> Path | None:
        if not init:
            return None
        if init == "default":
            init = next(iter(self.store.conf["fighter"].values()))["policy"]
        path = self.root / init
        if path.is_dir():
            path = path / ("best.npz" if (path / "best.npz").exists() else "policy.npz")
        if not path.is_file():
            raise ValueError(f"no policy at {init}")
        return path

    def training(self, job: dict, record: dict, code: Path, before: dict | None
                 ) -> tuple[dict, Path]:
        recipe = job["recipe"]
        if record["segments"]:
            segment = record["next"]
        else:
            init = self.init_path(recipe.get("init", ""))
            segment = {"name": recipe["name"], "init": str(init) if init else "",
                       "steps": total_steps(recipe, code), "before": 0, "set": []}
        sets = [*recipe.get("set", []), *segment["set"]]
        if segment["init"]:
            sets.append(f"ppo.init={wsl_path(segment['init'])}")
        sets.append(f"out.root={wsl_path(self.root / 'runs')}")
        command = " ".join(
            [PYTHON, "-m", "train.ppo", "--name", shlex.quote(segment["name"]), "--config",
             shlex.quote(recipe.get("config", "train/configs/ppo.toml")),
             *(f"--set {shlex.quote(s)}" for s in sets)])
        return segment, self.script(job, code, command)

    def settle_training(self, job: dict, record: dict) -> None:
        segment = record["segments"][-1]
        run = self.root / "runs" / segment["name"]
        config = ppo_config(run)
        total = config.get("total_steps", segment["steps"])
        checkpoint, made = saved_steps(run) if config else (None, 0)
        if finished(run) or (made and total - made < ENOUGH):
            best = run / "best.npz"
            job["policy"] = (best if best.exists() else checkpoint or best) \
                .relative_to(self.root).as_posix()
            job["done"] = job["units"] = round((segment["before"] + total) / 1e6)
            self.note(job, record)
            self.close(job, "done")
            self.hook(job)
            return
        job["done"] = round((segment["before"] + made) / 1e6)
        n = len(record["segments"])
        if n >= SEGMENTS or (not made and n > 1):
            self.note(job, record)
            why = f"died {n} times" if n >= SEGMENTS else "died again without getting anywhere"
            self.close(job, "failed", f"{segment['name']} {why}: {self.log_tail(job)}")
            return
        after = {k: segment[k] for k in ("init", "steps", "before", "set")}
        if made:
            left = total - made
            sets = [*segment["set"], f"ppo.total_steps={left}"]
            if config.get("anneal_lr", True) and "lr" in config:
                # lr goes linearly to 0 over a run: go on from where it had got to.
                sets.append(f"ppo.lr={config['lr'] * left / total:.3g}")
            if config.get("value_warmup"):
                sets.append("ppo.value_warmup=0")        # these values fit already
            after = {"init": str(checkpoint), "steps": left, "set": sets,
                     "before": segment["before"] + made}
        base = job["recipe"]["name"]
        after["name"] = next(f"{base}{c}" for c in "bcdefghij"
                             if not (self.root / "runs" / f"{base}{c}").exists())
        record["next"] = after
        self.note(job, record)
        job |= {"status": "queued", "reason": f"{segment['name']} stopped at "
                f"{made / 1e6:.0f}M of {total / 1e6:.0f}M steps: goes on as {after['name']}"}
        self.save(job)
        self.say(f"{job['id']}: {job['reason']}")

    def hook(self, job: dict) -> None:
        try:
            self.on_trained(job)
        except Exception as e:          # the run is done either way; don't call it for ever
            self.needs_you = f"{job['id']} trained, but queueing its checks failed: {e}"
            self.say(self.needs_you)
            self.beat("idle")
        self.note(job, self.record(job) | {"hooked": True})

    # ------------------------------------------------------------ sim comparison

    def outputs(self, job: dict) -> list[Path]:
        return [self.folder / f"{job['id']}.{k}.json" for k in ("rooms", "sequences")]

    def policies(self, job: dict, before: dict | None) -> list[Path]:
        """The new policy, then those it is compared with."""
        new = job.get("policy", "")
        if before and before.get("kind") == "train" and before.get("policy"):
            # A run that had to be continued ends under another name than its recipe's.
            if not new or new == f"runs/{before['recipe']['name']}/best.npz":
                new = before["policy"]
        out = []
        for p in [new, *job.get("versus", [])]:
            out.append(self.init_path(p))
            if out[-1] is None:
                raise ValueError("no policy to compare")
        return out

    def comparison(self, job: dict, record: dict, code: Path, before: dict | None
                   ) -> tuple[dict, Path]:
        paths = self.policies(job, before)
        outputs = self.outputs(job)
        for p in outputs:
            p.unlink(missing_ok=True)
        each = [PYTHON, "-m", "train.sim_eval",
                *(shlex.quote(wsl_path(p)) for p in paths), "--rooms", str(ROOMS)]
        command = " && ".join(
            " ".join([*each, *how, "--no-save", "--json", shlex.quote(wsl_path(out))])
            for how, out in zip(([], ["--sequence", str(SEQUENCE)]), outputs, strict=True))
        segment = {"name": job["id"], "policies": [str(p) for p in paths]}
        script = self.script(job, code, command, " XLA_PYTHON_CLIENT_PREALLOCATE=false")
        return segment, script

    def settle_comparison(self, job: dict, record: dict) -> None:
        self.note(job, record)
        outputs = self.outputs(job)
        rooms, sequences = (read_json(p) for p in outputs)
        if not rooms or not sequences:
            job["tries"] = job.get("tries", 0) + 1
            if job["tries"] >= TRIES:
                self.close(job, "failed", f"the sim evals stopped: {self.log_tail(job)}")
            else:
                job["status"] = "queued"
                self.save(job)
            return
        names = [p.parent.name if p.stem in ("best", "policy") else p.stem
                 for p in map(Path, record["segments"][-1]["policies"])]
        call, text = compare(names, rooms["policies"], sequences["policies"],
                             MARGIN | job.get("margin", {}))
        write_json(self.store.home / "verdicts" / f"{job['id']}.json",
                   {"sim": {"call": call, "text": text, "main": {}, "lines": [], "note": ""}})
        # Kept where a hand-run sim_eval saves: eval.ledger ranks the latest one.
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for src, folder in zip(outputs, ("", "sequences"), strict=True):
            dest = self.root / "eval" / "sim_evals" / folder
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest / f"{stamp}.json")
        job["done"] = job["units"] = 2
        self.close(job, "done")


def start_recipes(store: Store, root: Path = ROOT) -> list[str]:
    """Queues every approved recipe whose batch is complete. Returns the new jobs' ids."""
    conf = recipes(root / "train" / "recipes.toml")
    known = {j["recipe"]["id"] for j in store.jobs() if j.get("kind") == "train"}
    return [store.add_training(x)["id"] for i, x in conf["recipe"].items()
            if i not in known and not due(x, conf["batch"], root=root)]


def queue_checks(lane: Gpu, job: dict) -> None:
    """What training made goes through `candidate`: the sim first, on the code it trained on."""
    first = lane.record(job)["segments"][0].get("init", "")
    try:
        lane.store.add("candidate", job["policy"], commit=job["commit"], init=first)
    except (ValueError, KeyError) as e:
        lane.store.tell(f"{job['name']} is trained, but its checks aren't queued: {e}",
                        decide=True)
    else:
        lane.store.tell(f"{job['name']} is trained; its checks are queued.")


def run(lane: Gpu, once: bool = False) -> None:
    """The lane's loop, in the runner."""
    lane.on_trained = lambda job: queue_checks(lane, job)
    said, looked = "", 0.0
    lane.recover()
    while True:
        try:
            if time.time() - looked > 60:
                looked = time.time()
                try:
                    for jid in start_recipes(lane.store, lane.root):
                        lane.say(f"{jid} queued: its recipe is approved and complete")
                    said = ""
                except (OSError, ValueError) as e:       # half written, or a mistake in it
                    if str(e) != said:
                        said = str(e)
                        lane.say(f"can't use recipes.toml: {e}")
            busy = lane.turn()
        except Exception as e:                           # as for the games: not the end of it
            lane.say(f"stopped, trying again in a minute: {e!r}")
            time.sleep(60)
            continue
        if once and not busy:
            return
        if not busy:
            time.sleep(lane.poll)


def text(store: Store) -> str:
    """The recipes and what each waits for, for `evalq train`."""
    conf = recipes(store.root / "train" / "recipes.toml")
    jobs = {j["recipe"]["id"]: j for j in store.jobs() if j.get("kind") == "train"}
    out = [f"{i} ({x['name']}): " + (
        f"{jobs[i]['status']}, {jobs[i]['done']}/{jobs[i]['units']} million steps"
        if i in jobs else due(x, conf["batch"], root=store.root)
        or "starts within a minute, if the runner is going")
        + f"\n    {', '.join(c['what'] for c in x['changes'])}"
        for i, x in conf["recipe"].items()]
    return "\n".join(out) or "no recipes yet (train/recipes.toml says how to write one)"


def compare(names: list[str], rooms: list[dict], sequences: list[dict], margin: dict
            ) -> tuple[str, str]:
    """"worse" or "unclear", judged against the first of the others (what it was trained from).
    Never "better": sim scores choose what gets game time, not what is adopted."""
    each = [f"{n} {r['clear_rate']:.1%} and {s['rooms_cleared']:.2f}"
            for n, r, s in zip(names, rooms, sequences, strict=True)]
    what = f"single rooms cleared and rooms per run of {SEQUENCE}: {', '.join(each)}"
    if len(names) < 2:
        return "unclear", f"Nothing to compare with in the sim; {what}."
    lost = sequences[1]["rooms_cleared"] - sequences[0]["rooms_cleared"]
    drop = rooms[1]["clear_rate"] - rooms[0]["clear_rate"]
    worse = lost > margin["rooms_cleared"] or drop > margin["clear_rate"]
    head = f"Worse in the sim than {names[1]}" if worse else f"Not worse in the sim than {names[1]}"
    return ("worse" if worse else "unclear"), f"{head} ({what})."
