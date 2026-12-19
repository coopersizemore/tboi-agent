"""Floor-suite evaluation in the real game (SPEC §14).

    python -m eval.run_eval --harvest 10            # collect 10 seeds into the suite file
    python -m eval.run_eval                         # play every seed in the suite
    python -m eval.run_eval --seeds 2               # only the first 2

Start the game (normal difficulty, any run in progress), then this. For each
seed it runs `restart <character>` then `seed <seed>`, lets the scripted agent
play, and stops at: success (reached `stop_stage`), death, timeout, or stuck.
Results go to eval/results/<timestamp>/: results.jsonl (one line per seed) and
summary.md.

In-game: F5 toggles control (take over), F8 skips the current seed.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent.controller import AgentController
from agent.policy_combat import add_policy_args, combat_from_args
from bridge import schema as S
from bridge.server import Controller, serve

SUITES = Path(__file__).parent / "suites"
RESULTS = Path(__file__).parent / "results"


@dataclass
class Suite:
    path: Path
    name: str
    character: int
    stop_stage: int
    max_steps: int
    room_steps: int
    seeds: list[str]

    @classmethod
    def load(cls, path: Path | str) -> Suite:
        path = Path(path)
        with open(path, "rb") as f:
            c = tomllib.load(f)
        return cls(path, c["name"], int(c["character"]), int(c["stop_stage"]),
                   int(c["max_steps"]), int(c["room_steps"]), list(c.get("seeds", [])))

    def save_seeds(self, seeds: list[str]) -> None:
        """Rewrite the `seeds = [...]` line, keeping the rest of the file (and its comments)."""
        text = self.path.read_text(encoding="utf-8")
        line = "seeds = [" + ", ".join(f'"{s}"' for s in seeds) + "]"
        new, n = re.subn(r"^seeds\s*=\s*\[.*?\]", line, text, count=1, flags=re.M | re.S)
        if n != 1:
            new = text.rstrip() + "\n" + line + "\n"
        self.path.write_text(new, encoding="utf-8")
        self.seeds = list(seeds)


def same_seed(a: str, b: str) -> bool:
    return a.replace(" ", "").upper() == b.replace(" ", "").upper()


class EvalController(Controller):
    """Drives restarts and seeds around an AgentController, and scores each run."""

    HOTKEYS = {"F8": "skip"}       # give up on the current seed

    def __init__(self, suite: Suite, out_dir: Path | None, harvest: int = 0,
                 agent: AgentController | None = None) -> None:
        self.suite = suite
        self.out_dir = out_dir
        self.harvest = harvest
        self.harvested: list[str] = []
        self.agent = agent or AgentController("play")
        self.results: list[dict] = []
        self.index = 0
        self.state = "init"          # init | restarting | seeding | running | done
        self.commands: list[str] = []
        self.seed_tries = 0
        self._new_run_counters()

    def _new_run_counters(self) -> None:
        self.steps = 0
        self.room_id = None
        self.room_steps = 0
        self.stage = 0
        self.t0 = time.monotonic()

    @property
    def seed(self) -> str | None:
        return self.suite.seeds[self.index] if self.index < len(self.suite.seeds) else None

    # ------------------------------------------------------------------ Controller

    def on_encoded(self, obs: dict) -> None:
        self.agent.on_encoded(obs)

    def observe(self, msg: dict) -> None:
        self.agent.observe(msg)              # F5 takeovers: the agent keeps up with the room

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        if self.state == "init":
            self._start_next()
        if self.state != "running":
            return 0, 0
        move, shoot = self.agent.act(msg, step)
        self.steps += 1
        w = self.agent.world
        self.stage = max(self.stage, w.stage)
        if w.room_id != self.room_id:
            self.room_id, self.room_steps = w.room_id, 0
        self.room_steps += 1
        if self.steps >= self.suite.max_steps:
            self._finish("timeout")
        elif self.room_steps >= self.suite.room_steps:
            self._finish("stuck")
        return move, shoot

    def on_event(self, msg: dict) -> None:
        name = msg.get("name")
        if name == "game_started" and not msg.get("continued"):
            self._on_game_started(str(msg.get("seed", "")))
            return
        if self.state != "running":
            return
        self.agent.on_event(msg)
        if name == "new_level":
            stage = int(msg.get("stage", 0))
            self.stage = max(self.stage, stage)
            if stage >= self.suite.stop_stage:
                self._finish("success")
        elif name == "game_end":
            self._finish("death" if msg.get("gameover", True) else "ended")

    def take_commands(self) -> list[str]:
        out, self.commands = self.commands, []
        return out

    def user_command(self, line: str) -> bool:
        if line.strip() == "skip":
            if self.state == "running":
                self._finish("skipped")
            else:
                print(f"skip: no seed is playing right now (state: {self.state})"
                      + (": the eval is finished, type `quit`" if self.state == "done" else ""))
            return True
        return self.agent.user_command(line)

    def status(self) -> str:
        if self.state == "running":
            return f"seed {self.index + 1}/{len(self.suite.seeds)} {self.seed} | " \
                   + self.agent.status()
        if self.state == "done":
            return (f"EVAL FINISHED ({len(self.results)} seeds): the agent is idle. "
                    "Type `quit` in the terminal. F5 lets you play.")
        if self.harvest:
            return f"harvesting {len(self.harvested)}/{self.harvest}"
        return self.state

    def debug(self) -> dict | None:
        return self.agent.debug() if self.state == "running" else {"eval": self.state}

    # ------------------------------------------------------------------ flow

    def _start_next(self) -> None:
        if not self.harvest and self.seed is None:
            self._done()
            return
        self.state = "restarting"
        self.seed_tries = 0
        self.commands.append(f"restart {self.suite.character}")

    def _on_game_started(self, seed: str) -> None:
        if self.state == "restarting" and self.harvest:
            if seed and not any(same_seed(seed, s) for s in self.harvested):
                self.harvested.append(seed)
                print(f"harvested seed {len(self.harvested)}/{self.harvest}: {seed}")
            if len(self.harvested) >= self.harvest:
                self.suite.save_seeds(self.harvested)
                print(f"wrote {len(self.harvested)} seeds to {self.suite.path}")
                self._done()
            else:
                self.commands.append(f"restart {self.suite.character}")
            return
        if self.state == "restarting":
            self.state = "seeding"
            self.commands.append(f"seed {self.seed}")
        elif self.state == "seeding":
            if same_seed(seed, self.seed):
                self.state = "running"
                self.agent.reset()
                self._new_run_counters()
                print(f"=== seed {self.index + 1}/{len(self.suite.seeds)}: {self.seed}")
            elif self.seed_tries < 2:
                self.seed_tries += 1
                print(f"got seed {seed!r}, wanted {self.seed!r}; retrying")
                self.commands.append(f"seed {self.seed}")
            else:
                self._record("seed_failed")
                self.index += 1
                self._start_next()

    def _finish(self, outcome: str) -> None:
        self._record(outcome)
        self.index += 1
        self._start_next()

    def _record(self, outcome: str) -> None:
        a = self.agent
        rooms = max(a.rooms_entered, 1)
        r = {
            "seed": self.seed, "outcome": outcome, "low_level": a.low_level,
            "stage_reached": self.stage,
            "floors_cleared": max(0, self.stage - 1),     # every run starts on stage 1
            "rooms_entered": a.rooms_entered,
            "steps": self.steps,
            "wall_s": round(time.monotonic() - self.t0, 1),
            "hits": dict(a.damage.hits),
            "hits_total": a.damage.total,
            "hits_per_room": round(a.damage.total / rooms, 3),
            "intentional_hits": a.damage.intentional,
            "machine_hits": a.damage.machine,
            "half_hearts_lost": a.damage.half_hearts,
            "counts": {k: v for k, v in a.room.counts.items() if v},
        }
        self.results.append(r)
        print(f"--- {outcome}: stage {r['stage_reached']}, rooms {r['rooms_entered']}, "
              f"hits {r['hits_total']}, {r['wall_s']} s")
        if self.out_dir:
            with open(self.out_dir / "results.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")

    def _done(self) -> None:
        self.state = "done"
        if self.results and self.out_dir:
            text = summarize(self.results, self.suite, self.agent.low_level)
            (self.out_dir / "summary.md").write_text(text, encoding="utf-8")
            print(text)
            print(f"results in {self.out_dir}")
        print("eval finished: type `quit`")


def summarize(results: list[dict], suite: Suite, low_level: str = "scripted") -> str:
    n = len(results)
    ok = sum(r["outcome"] == "success" for r in results)
    per_room = [r["hits_per_room"] for r in results]
    tiers: dict[str, int] = {}
    for r in results:
        for k, v in r["hits"].items():
            tiers[k] = tiers.get(k, 0) + v
    lines = [
        f"# Eval: {suite.name}",
        "",
        f"- commit `{_git_rev()}`, schema v{S.SCHEMA_VERSION}",
        f"- fighter (low level): {low_level}",
        f"- success (reached stage {suite.stop_stage}): **{ok}/{n}**",
        f"- outcomes: {_count(r['outcome'] for r in results)}",
        f"- hits per room: mean {statistics.mean(per_room):.2f}, "
        f"p90 {_p90(per_room):.2f}",
        f"- hits by tier: {tiers or 0}",
        "",
        "| seed | outcome | stage | rooms | hits | hits/room | stuck | door fails | time (s) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        c = r["counts"]
        lines.append(f"| {r['seed']} | {r['outcome']} | {r['stage_reached']} | "
                     f"{r['rooms_entered']} | {r['hits_total']} | {r['hits_per_room']} | "
                     f"{c.get('stuck', 0)} | {c.get('door_failed', 0)} | {r['wall_s']} |")
    return "\n".join(lines) + "\n"


def _count(xs) -> str:
    d: dict[str, int] = {}
    for x in xs:
        d[x] = d.get(x, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(d.items()))


def _p90(xs: list[float]) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(0.9 * len(s)))] if s else 0.0


def _git_rev() -> str:
    # stdin=DEVNULL: the bridge's stdin thread sits in a blocking read, and on
    # Windows a child inheriting a *pipe* stdin (the dashboard's jobs) can't start
    # until that read completes, so this hung the eval until the next stdin line.
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              stdin=subprocess.DEVNULL, text=True, check=True,
                              timeout=10).stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return "unknown"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run the floor suite in the real game")
    p.add_argument("--suite", default=str(SUITES / "basement.toml"))
    p.add_argument("--harvest", type=int, default=0,
                   help="instead of evaluating, collect N seeds into the suite file")
    p.add_argument("--seeds", type=int, default=0, help="evaluate only the first N seeds")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--no-log", action="store_true", help="don't log the session to data/eval")
    add_policy_args(p)
    args = p.parse_args(argv)
    combat = combat_from_args(args)

    suite = Suite.load(args.suite)
    if args.seeds:
        suite.seeds = suite.seeds[: args.seeds]
    if not args.harvest and not suite.seeds:
        p.error(f"{suite.path} has no seeds: run with --harvest 10 first")
    out_dir = None
    if not args.harvest:
        out_dir = RESULTS / (time.strftime("%Y%m%d-%H%M%S")
                             + (f"-{combat.name}" if combat else ""))
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"results -> {out_dir}")

    args.mode, args.out, args.delay_ms = "control", "data/eval", 0.0
    args.no_log = args.no_log or bool(args.harvest)
    agent = AgentController("play", combat=combat)
    serve(args, EvalController(suite, out_dir, harvest=args.harvest, agent=agent))


if __name__ == "__main__":
    main()
