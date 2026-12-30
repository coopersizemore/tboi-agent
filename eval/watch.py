"""Waits for something worth a look in the eval queue or a training run, says it, and ends.

    python -m eval.evalq watch          # until there's news (start it in the background)
    python -m eval.evalq watch --once   # what happened since the last watch, without waiting

For the session that oversees the queue (the /oversee skill): waiting costs it nothing, and the
end of this program wakes it. News is:
- a job that finished, failed or was skipped, and a verdict that came in later;
- a game that needs a person, no runner while jobs wait, a job without progress, an empty or
  blocked queue. Each is told once, and again only after it was over in between;
- a training run that finished or stopped (runs/ here and in the worktrees);
- what the runner did by itself, or leaves to the user (data/evalq/news.jsonl), and a release
  of the bot that is due.

What has been told is kept in data/evalq/watch.json, so nothing is lost between two watches.
It only looks: it never presses a key, starts anything or changes the queue.
"""

from __future__ import annotations

import json
import socket
import sys
import time
from collections.abc import Callable

from bridge import games

LOCK_PORT = 8129               # one watch at a time; 8123-8127 are the games' and the runner's
POLL_S = 30.0
GRACE_S = 120.0                # a problem has to last this long: some pass by themselves
STALL_S = 2 * 3600.0           # no unit finished for this long. The longest runs take over an hour
TRAIN_S = 15 * 60.0            # a training run writes every few seconds, less often at an eval
CLOSED = ("done", "failed", "skipped")


class Watch:
    def __init__(self, store, clock: Callable[[], float] = time.time) -> None:
        self.store, self.clock = store, clock
        self.file = store.home / "watch.json"
        self.now = clock()
        self.since: dict[str, tuple[object, float]] = {}   # key -> what it was, since when

    def lasted(self, key: str, value: object) -> float:
        """For how long `value` has been the same, as far as this watch saw."""
        if key not in self.since or self.since[key][0] != value:
            self.since[key] = (value, self.now)
        return self.now - self.since[key][1]

    # ------------------------------------------------------------ what there is

    def problems(self, jobs: list[dict]) -> dict[str, str]:
        """What needs someone now, by a key that stays the same while it lasts."""
        out = {}
        waiting = [j for j in jobs if j["status"] in ("queued", "running") and not j["hold"]]
        if not waiting:
            from eval.evalq import RELEASE_DAYS, bot_changes
            n, days = bot_changes(self.store)
            return {"empty": "The queue is empty: the games have nothing to play."
                    + (f" {n} changes to the bot wait for a release (`evalq cut`)."
                       if n and days >= RELEASE_DAYS else "")}
        main = self.store.runner()
        if not main["alive"]:
            if self.store.settings()["paused"]:
                return {}
            return {"runner": f"The runner isn't running, {len(waiting)} jobs wait "
                              "(python -m eval.evalq start; its log: data/evalq/runner.log)."}
        states = []
        for n in games.PORTS:
            r = self.store.runner(n)
            if r["alive"]:
                states.append(r.get("state"))
                if r.get("needs_you"):
                    out[f"game {n}: {r['needs_you']}"] = f"Game {n}: {r['needs_you']}"
        if "idle" in states and not any(j["status"] == "running" for j in waiting):
            why = "; ".join(f"{k}: {v}" for k, v in main.get("blocked", {}).items())
            out["blocked"] = f"No job can play. {why}"
        return out

    def stalled(self, jobs: list[dict]) -> dict[str, str]:
        out = {}
        for j in jobs:
            if j["status"] == "running":
                t = self.lasted(f"job {j['id']}", j["done"])
                if t >= STALL_S:
                    out[f"stall {j['id']} {j['done']}"] = (
                        f"{j['id']} has been at {j['done']}/{j['units']} for {t / 3600:.1f} h "
                        f"(game {j.get('game', 1)}): stuck, or a very long run.")
        return out

    def runs(self, before: dict[str, str]) -> dict[str, str]:
        """Every training run: training, done or stopped."""
        root, out = self.store.root, {}
        for conf in [*root.glob("runs/*/config.json"),
                     *root.glob(".claude/worktrees/*/runs/*/config.json")]:
            d = conf.parent
            key = d.relative_to(root).as_posix()
            times = {f: (d / f).stat().st_mtime if (d / f).exists() else 0.0
                     for f in ("config.json", "metrics.jsonl", "policy.npz", "summary.md")}
            wrote = max(times.values())
            if times["summary.md"] >= times["config.json"]:
                out[key] = "done"
            elif before.get(key) == "training":
                # By what this watch saw, not by the file's age: the laptop may have slept.
                out[key] = "stopped" if self.lasted(f"run {key}", wrote) >= TRAIN_S \
                    else "training"
            else:
                out[key] = "training" if self.now - wrote < TRAIN_S else "stopped"
        return out

    def train_line(self, key: str, state: str) -> str:
        d = self.store.root / key
        steps, total = 0, 0
        try:
            total = json.loads((d / "config.json").read_text("utf-8"))["ppo"]["total_steps"]
            lines = (d / "metrics.jsonl").read_text("utf-8").splitlines()
            steps = next((json.loads(x)["steps"] for x in reversed(lines) if x.endswith("}")), 0)
        except (OSError, KeyError, TypeError, ValueError):
            pass                                       # another trainer, or nothing written yet
        at = f" at {steps / 1e6:.0f}M of {total / 1e6:.0f}M steps" if total else ""
        if state == "done":
            return f"Training {key} finished{at}: see its summary.md."
        return f"Training {key} STOPPED{at} without a summary: it crashed or was ended."

    # ------------------------------------------------------------ news

    def look(self) -> tuple[list[str], dict]:
        """(the news, what to remember once it has been told)"""
        now = self.clock()
        if now - self.now > 5 * POLL_S:                # the laptop slept: nothing stood still
            self.since.clear()
        self.now = now
        old = self.store_file()
        jobs, news = self.store.jobs(), []
        said = self.store.news()
        if old is not None:
            news += [("FOR THE USER TO DECIDE: " if n["decide"] else "") + n["text"]
                     for n in said[old.get("said", 0):]]
        seen = {}
        for j in self.store.wholes():
            texts = {n: v["text"] for n, v in self.store.verdicts(j["id"]).items()}
            seen[j["id"]] = {"status": j["status"], "verdicts": sorted(texts)}
            if old is None or j["status"] not in CLOSED:
                continue
            was = old["jobs"].get(j["id"], {"status": "", "verdicts": []})
            fresh = [n for n in texts if n not in was["verdicts"]]
            if was["status"] != j["status"]:
                why = f" ({j['reason']})" if j.get("reason") else ""
                news.append(f"{j['id']}: {j['status']}, {j['done']}/{j['units']}{why}")
            elif fresh:
                news.append(f"{j['id']}: a new verdict")
            news += [f"  against {n}: {texts[n]}" for n in fresh]
        runs = self.runs(old["runs"] if old else {})
        if old is not None:
            news += [self.train_line(k, s) for k, s in runs.items()
                     if s != "training" and old["runs"].get(k) != s]
        now_wrong = {**self.problems(jobs), **self.stalled(jobs)}
        for key in [k for k in self.since if k.startswith("wrong ") and k[6:] not in now_wrong]:
            del self.since[key]
        told = [k for k in (old or {}).get("told", []) if k in now_wrong]
        for key, text in now_wrong.items():
            lasted = self.lasted(f"wrong {key}", True)
            if key not in told and (lasted >= GRACE_S or key.startswith("stall ")):
                news.append(f"NEEDS A LOOK: {text}")
                told.append(key)
        return news, {"jobs": seen, "runs": runs, "told": told, "said": len(said)}

    def store_file(self) -> dict | None:
        from eval.evalq import read_json
        return read_json(self.file)

    def remember(self, state: dict) -> None:
        from eval.evalq import write_json
        if state != self.store_file():
            write_json(self.file, state)

    def going_on(self, state: dict) -> str:
        """One line: what plays and trains now."""
        jobs = self.store.jobs()
        parts = [f"game {j.get('game', 1)} {j['id']} {j['done']}/{j['units']}"
                 for j in jobs if j["status"] == "running"]
        parts += [f"training {k}" for k, s in state["runs"].items() if s == "training"]
        queued = sum(j["status"] == "queued" for j in jobs)
        return "Now: " + ", ".join([*parts, f"{queued} queued"])


def watch(store, once: bool = False, poll: float = POLL_S) -> None:
    lock = socket.socket()
    if sys.platform == "win32":
        lock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        raise SystemExit("another watch is already going: one session oversees the queue") from None
    with lock:
        w = Watch(store)
        while True:
            news, state = w.look()
            if news or once:
                print("\n".join([*(news or ["No news since the last watch."]),
                                 w.going_on(state)]), flush=True)
            w.remember(state)                          # after it was said, so nothing gets lost
            if news or once:
                return
            time.sleep(poll)


