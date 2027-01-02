"""Floor-suite evaluation in the real game (SPEC §14).

    python -m eval.run_eval --harvest 10            # collect 10 seeds into the suite file
    python -m eval.run_eval                         # play every seed in the suite
    python -m eval.run_eval --seeds 2               # only the first 2
    python -m eval.run_eval --suite eval/suites/endless.toml   # random seeds (random_seeds = N)
    python -m eval.run_eval --suite eval/suites/endless.toml --policy runs/<new> \
        --seeds-from eval/results/<ts>      # the seeds another bot played, in the same order
    python -m eval.run_eval --suite eval/suites/endless.toml --seeds 75 \
        --arm new=runs/<new> --arm old=runs/<old>   # both on every seed, in random order

Start the game (hard, as every logged eval; any run in progress), then this. For each
seed it runs `restart <character>` then `seed <seed>`, lets the scripted agent
play, and stops at: success (reached `stop_stage`, or won), death, timeout, or stuck.
A run is won only when the game itself ends it by an ending (the `game_end` event without
game over). After a last boss he walks into the big chest, which ends the run or, with the
matching photo, leads on to the Chest or the Dark Room. A chest that does nothing ends the
run as `chest_unopened`; a new run nobody asked for, as `restarted`. Neither counts as won.
Results go to eval/results/<timestamp>-<fighter>-<suite>/: results.jsonl (one line per seed) and
summary.md. A suite with `random_seeds = N` plays N fresh random seeds instead of
its `seeds` list (needs mod >= 0.3.5 for `agent_seed`); results record each one.

Seeds differ a lot, so compare two bots on the same ones: `--seeds-from` when one side
has played already, `--arm` when neither has. Each arm gets its own results dir (same
timestamp, the arm's name behind it), and `eval.budget A --vs B` pairs them by seed.
Type `finish` to stop cleanly after the current run.

In-game: F5 toggles control (take over), F8 skips the current seed.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import time
import tomllib
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agent.controller import AgentController
from agent.policy_combat import add_policy_args, combat_from_args
from bridge import schema as S
from bridge.games import CHOICES, game_port, press_space
from bridge.server import Controller, serve
from eval.counting import FINAL_STAGE, beat_final_boss, succeeded
from eval.suite_id import with_abilities
from tools.names import folder, label, with_label
from tools.provenance import git_rev

SUITES = Path(__file__).parent / "suites"
LOOP_VISITS, LOOP_ROOMS = 60, 4    # so many room changes among so few rooms: he is stuck
CHEST_STEPS = 450   # decision steps (30 s) beside the untouched big chest: it can't be opened
RETRY_S = 20.0      # a restart or seed the game has played on through: ask again
# In every results row. Rows without it (before 2026-12-24) counted the big chest after Isaac
# or Satan as a win and stopped there.
WIN_RULE = "ending"
# The eval queue runs a frozen copy of the code, whose results belong in the repo.
RESULTS = Path(os.environ.get("TBOI_RESULTS") or Path(__file__).parent / "results")


@dataclass
class Suite:
    path: Path
    name: str
    character: int
    stop_stage: int
    max_steps: int
    room_steps: int
    seeds: list[str]
    random_seeds: int = 0     # > 0: play this many random seeds, ignoring `seeds`

    @classmethod
    def load(cls, path: Path | str) -> Suite:
        path = Path(path)
        with open(path, "rb") as f:
            c = tomllib.load(f)
        return cls(path, c["name"], int(c["character"]), int(c["stop_stage"]),
                   int(c["max_steps"]), int(c["room_steps"]), list(c.get("seeds", [])),
                   int(c.get("random_seeds", 0)))

    def save_seeds(self, seeds: list[str]) -> None:
        """Rewrite the `seeds = [...]` line, keeping the rest of the file (and its comments)."""
        text = self.path.read_text(encoding="utf-8")
        line = "seeds = [" + ", ".join(f'"{s}"' for s in seeds) + "]"
        new, n = re.subn(r"^seeds\s*=\s*\[.*?\]", line, text, count=1, flags=re.M | re.S)
        if n != 1:
            new = text.rstrip() + "\n" + line + "\n"
        self.path.write_text(new, encoding="utf-8")
        self.seeds = list(seeds)


NO_ABILITIES = "-no-abilities"
WEIGH_EXPLORE = "-weigh-explore"
ARM_OPTIONS = ("beams", "shield", "standoff", "release", "sample", "no-abilities", "weigh-explore")
RANDOM = "random"      # stands in for a random seed until the game has picked it
FRESH_STEPS = 300      # `finish` this early (20 s) drops the run instead of playing it out
INIT_STALL_S = 2.0     # connected but no obs this long: a death screen or prompt
# After a win the game plays a cutscene and goes to its title screen, where commands don't run.
# Five presses of space lead back into a run (cutscene, title, save file, New Run, start), in the
# save file it had. Done before the eval queue's own presses would begin (90 s of silence).
ENDING_S, ENDING_EVERY_S, ENDING_PRESSES = 15.0, 8.0, 8
# The Lamb's "victory lap?" prompt stops the game before it says that the run is won.
PROMPT_STAGE, PROMPT_S, PROMPT_PRESSES = 11, 60.0, 2


def played_seeds(dirs: list[Path]) -> list[str]:
    """The seeds of some floor evals in the order they were played, each once."""
    out: list[str] = []
    for d in dirs:
        path = d / "results.jsonl" if d.is_dir() else d
        if not path.exists():
            raise SystemExit(f"no results at {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line) if line.strip() else {}
            if "challenge" in r:
                raise SystemExit(f"{d} is a room eval: it has no run seeds")
            if r and r["outcome"] not in ("seed_failed", "skipped") \
                    and not any(same_seed(r["seed"], s) for s in out):
                out.append(r["seed"])
    return out


def make_arms(specs: list[str], stamp: str, root: Path | None = None,
              suite: str = "") -> list[Arm]:
    """`NAME=POLICY[+beams][+shield][+standoff][+release][+sample][+no-abilities]
    [+weigh-explore]`, or `NAME=scripted`."""
    arms: list[Arm] = []
    for spec in specs:
        name, eq, what = spec.partition("=")
        policy, *options = what.split("+")
        if not eq or not re.fullmatch(r"[\w.-]+", name) or not policy:
            raise SystemExit(f"--arm {spec}: write it as NAME=POLICY or NAME=POLICY+beams")
        if any(o not in ARM_OPTIONS for o in options):
            raise SystemExit(f"--arm {spec}: options are +{', +'.join(ARM_OPTIONS)}")
        if {"no-abilities", "weigh-explore"} <= set(options):
            raise SystemExit(f"--arm {spec}: weigh-explore is part of the abilities")
        if name in [a.name for a in arms]:
            raise SystemExit(f"--arm: two arms are called {name}")
        combat = None if policy == "scripted" else combat_from_args(argparse.Namespace(
            policy=policy, **{o: o in options for o in ("beams", "shield", "standoff",
                                                        "release", "sample")}))
        out_dir = (root or RESULTS) / with_label(stamp, label(name, suite))
        arms.append(Arm(name, AgentController("play", combat=combat,
                                              abilities="no-abilities" not in options,
                                              weigh_explore="weigh-explore" in options), out_dir))
    return arms


def fighter_label(agent: AgentController) -> str:
    """The low level's name, marked when the strategy layer is off (`--no-abilities`) or weighs
    exploring (`--weigh-explore`)."""
    return (agent.low_level + ("" if agent.abilities else NO_ABILITIES)
            + (WEIGH_EXPLORE if agent.weigh_explore else ""))


def same_seed(a: str, b: str) -> bool:
    return a.replace(" ", "").upper() == b.replace(" ", "").upper()


@dataclass
class Arm:
    """One of the setups that play the seeds. `name` is empty when there's only one."""
    name: str
    agent: AgentController
    out_dir: Path | None
    results: list[dict] = field(default_factory=list)


class EvalController(Controller):
    """Drives restarts and seeds around an AgentController, and scores each run."""

    HOTKEYS = {"F8": "skip"}       # give up on the current seed

    def __init__(self, suite: Suite, out_dir: Path | None, harvest: int = 0,
                 agent: AgentController | None = None, arms: list[Arm] | None = None,
                 played: int = 0, press: Callable[[], str] | None = None) -> None:
        self.suite = suite
        self.press = press          # presses space in this game's window; None: nobody does
        self.presses_made, self.press_at = 0, 0.0
        self.played = played         # runs of the same eval before this one, to count on from
        self.arms = arms or [Arm("", agent or AgentController("play"), out_dir)]
        self.order: list[int] = []   # the arms of this seed, in the order they play it
        self.pos = 0
        self.stopping = False        # `finish`: no new run after this one
        self._rev: str | None = None
        self.harvest = harvest
        self.harvested: list[str] = []
        self.results: list[dict] = []        # of every arm
        self.index = 0
        self.state = "init"          # init | restarting | seeding | running | leaving | done
        self.commands: list[str] = []
        self.seed_tries = 0
        self.rng = random.Random()
        self.wanted = ""             # the seed string asked for; random suites learn it on start
        if suite.random_seeds > 0 and not harvest:
            suite.seeds = [RANDOM] * suite.random_seeds
        self._shuffle_arms()
        self._new_run_counters()

    def _shuffle_arms(self) -> None:
        self.pos, self.order = 0, self.rng.sample(range(len(self.arms)), len(self.arms))

    @property
    def arm(self) -> Arm:
        return self.arms[self.order[self.pos]]

    @property
    def agent(self) -> AgentController:
        return self.arm.agent

    def _new_run_counters(self) -> None:
        self.steps = 0
        self.room_id = None
        self.room_steps = 0
        self.chest_steps = 0
        self.ending = False          # the game ended the run by an ending: it is won
        self.visits: deque[int] = deque(maxlen=LOOP_VISITS)
        self.stage = 0
        self.t0 = time.monotonic()

    @property
    def seed(self) -> str | None:
        return self.suite.seeds[self.index] if self.index < len(self.suite.seeds) else None

    @property
    def count(self) -> str:
        """Which run this is, of how many: "21/75" also when an interrupted eval goes on."""
        return f"{self.played + self.index + 1}/{self.played + len(self.suite.seeds)}"

    # ------------------------------------------------------------------ Controller

    def on_encoded(self, obs: dict) -> None:
        self.agent.on_encoded(obs)

    def observe(self, msg: dict) -> None:
        self.presses_made = 0
        self.agent.observe(msg)              # F5 takeovers: the agent keeps up with the room

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        self.presses_made = 0                # the game runs
        if self.state == "init":
            self._start_next()
        elif (self.state in ("restarting", "seeding")
              and time.monotonic() - self.asked_t >= RETRY_S):
            # He is still playing: the command was lost, or an ending swallowed it. Only here,
            # not on a stall: commands a stopped game hasn't read would all run when it wakes.
            print(f"the game played on for {RETRY_S:.0f} s without a new run: asking again")
            self._ask(self._seed_command() if self.state == "seeding"
                      else f"restart {self.suite.character}")
        elif self.state == "leaving" and time.monotonic() - self.asked_t >= RETRY_S:
            self._done()                     # back in a run, whoever started it
        if self.state != "running":
            return 0, 0
        move, shoot = self.agent.act(msg, step)
        self.steps += 1
        w = self.agent.world
        self.stage = max(self.stage, w.stage)
        if w.room_id != self.room_id:
            self.room_id, self.room_steps = w.room_id, 0
            self.visits.append(w.room_id)
        self.room_steps += 1
        # Over all his visits: with nothing left to do he walks in and out of the room.
        self.chest_steps += w.grid_ok and w.big_chest is not None
        if self.steps >= self.suite.max_steps:
            self._finish("timeout")
        elif self.chest_steps >= CHEST_STEPS:
            self._finish("chest_unopened")
        elif (self.room_steps >= self.suite.room_steps
              or len(self.visits) == LOOP_VISITS and len(set(self.visits)) <= LOOP_ROOMS):
            self._finish("stuck")
        return move, shoot

    def presses(self) -> list[str]:
        return self.agent.presses() if self.state == "running" else []

    def decisions(self) -> list[dict]:
        return self.agent.decisions()

    def on_event(self, msg: dict) -> None:
        name = msg.get("name")
        if name == "game_started" and not msg.get("continued") and self.state != "running":
            self._on_game_started(str(msg.get("seed", "")))
            return
        if self.state != "running":
            return
        if name == "game_started" and not msg.get("continued"):
            self._finish("restarted")    # before the agent resets: the row is the old run's
            return
        self.agent.on_event(msg)
        if name == "new_level":
            stage = int(msg.get("stage", 0))
            self.chest_steps = 0             # the chest led on
            self.stage = max(self.stage, stage)
            if stage >= self.suite.stop_stage:
                self._finish("success")
        elif name == "game_end":
            # Recorded here, before the silence of the cutscene and its prompts.
            self.ending = not msg.get("gameover", True)
            self._finish("success" if self.ending else "death")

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
        if line.strip() == "finish":
            self.stopping = True
            fresh = self.state == "running" and self.steps < FRESH_STEPS
            if self.state == "leaving":
                self._done()
            elif self.pos == 0 and (fresh or self.state in ("restarting", "seeding")):
                print("the next run had barely begun: stopping here")
                self._done()
            else:
                print("stopping after this run")
            return True
        return self.agent.user_command(line)

    def on_stall(self, seconds: float) -> None:
        # The death screen or a prompt: no obs, but `restart` works from there.
        if self.state == "init" and seconds >= INIT_STALL_S:
            print(f"the game sent no obs for {seconds:.1f} s: restarting it")
            self._start_next()
        elif self.press and self.ending and self.state in ("restarting", "leaving"):
            if self._press_space(seconds, ENDING_S, ENDING_EVERY_S, ENDING_PRESSES):
                return
            if self.state == "leaving" and seconds >= self.press_at + ENDING_EVERY_S:
                print("the game didn't get back into a run after the win")
                self._done()
        elif self.press and self.state == "running" and self.stage >= PROMPT_STAGE:
            self._press_space(seconds, PROMPT_S, PROMPT_S, PROMPT_PRESSES)

    def _press_space(self, silent: float, first: float, every: float, most: int) -> bool:
        """Press space if it is time to, after `silent` seconds without obs. False once all
        `most` presses are made."""
        if self.presses_made >= most:
            return False
        if silent >= (self.press_at + every if self.presses_made else first):
            self.presses_made, self.press_at = self.presses_made + 1, silent
            print(f"no obs for {silent:.0f} s{' after the win' if self.ending else ''}: "
                  f"{self.press()} (press {self.presses_made})")
        return True

    def status(self) -> str:
        if self.state == "running":
            arm = f"{self.arm.name} " if self.arm.name else ""
            return f"{arm}seed {self.count} {self.seed} | " \
                   + self.agent.status()
        if self.state == "done":
            return (f"EVAL FINISHED ({len(self.results)} seeds): the agent is idle. "
                    "Type `quit` in the terminal. F5 lets you play.")
        if self.harvest:
            return f"harvesting {len(self.harvested)}/{self.harvest}"
        return self.state

    def debug(self) -> dict | None:
        if self.state != "running":
            return {"eval": self.state}
        dbg = self.agent.debug()
        return {**(dbg or {}), "arm": self.arm.name} if self.arm.name else dbg

    # ------------------------------------------------------------------ flow

    def _start_next(self) -> None:
        if not self.harvest and (self.seed is None or self.stopping):
            if self.ending and self.press and not self.stopping:
                # Not left at the title screen, where the next eval couldn't reach the game.
                self.state = "leaving"
                self._ask(f"restart {self.suite.character}")
            else:
                self._done()
            return
        self.state = "restarting"
        self.seed_tries = 0
        self._ask(f"restart {self.suite.character}")

    def _ask(self, command: str) -> None:
        self.asked_t = time.monotonic()
        self.commands.append(command)

    def _on_game_started(self, seed: str) -> None:
        if self.state == "leaving":
            self._done()
            return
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
            self.wanted = seed
            self._ask(self._seed_command())
        elif self.state == "seeding":
            if self.seed == RANDOM and seed and not same_seed(seed, self.wanted):
                self.suite.seeds[self.index] = seed     # a new random run: play it
            if same_seed(seed, self.seed):
                self.state = "running"
                self.agent.reset()
                self._new_run_counters()
                print(f"=== seed {self.count}: {self.seed}")
            elif self.seed_tries < 2:
                self.seed_tries += 1
                print(f"got seed {seed!r}, wanted {self.seed!r}; retrying")
                self._ask(self._seed_command())
            else:
                self._finish("seed_failed")

    def _seed_command(self) -> str:
        if self.seed == RANDOM:
            return f"agent_seed {self.rng.randrange(1, 2**32)}"
        return f"seed {self.seed}"

    def _finish(self, outcome: str) -> None:
        self._record(outcome)
        self.pos += 1
        if self.pos == len(self.arms):
            self.index += 1
            self._shuffle_arms()
        self._start_next()

    def _record(self, outcome: str) -> None:
        a = self.agent
        rooms = max(a.rooms_entered, 1)
        r = {
            "seed": self.seed, "outcome": outcome, "low_level": fighter_label(a),
            "abilities": a.abilities, "weigh_explore": a.weigh_explore,
            "won": self.ending, "win_rule": WIN_RULE,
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
        arm = self.arm
        if arm.name:
            r["arm"] = arm.name
        self.results.append(r)
        arm.results.append(r)
        who = f"{arm.name} " if arm.name else ""
        print(f"--- {who}{outcome}: stage {r['stage_reached']}, rooms {r['rooms_entered']}, "
              f"hits {r['hits_total']}, {r['wall_s']} s")
        if arm.out_dir:
            with open(arm.out_dir / "results.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
            self._write_summary(arm)     # after every run, so a stopped eval keeps one

    def _write_summary(self, arm: Arm) -> str:
        self._rev = self._rev or git_rev()
        text = summarize(arm.results, self.suite, fighter_label(arm.agent), self._rev)
        (arm.out_dir / "summary.md").write_text(text, encoding="utf-8")
        return text

    def _done(self) -> None:
        self.state = "done"
        for arm in self.arms:
            if arm.results and arm.out_dir:
                print(self._write_summary(arm))
                print(f"results in {arm.out_dir}")
        print("eval finished: type `quit`")


def summarize(results: list[dict], suite: Suite, low_level: str = "scripted",
              rev: str | None = None) -> str:
    n = len(results)
    ok = sum(succeeded(r) for r in results)
    per_room = [r["hits_per_room"] for r in results]
    tiers: dict[str, int] = {}
    for r in results:
        for k, v in r["hits"].items():
            tiers[k] = tiers.get(k, 0) + v
    lines = [
        f"# Eval: {suite.name}",
        "",
        f"- commit `{rev or git_rev()}`, schema v{S.SCHEMA_VERSION}",
        f"- fighter (low level): {low_level}",
        f"- strategy layer (bombs, items, shops, special rooms): "
        f"{'on' if with_abilities(results) else 'off (--no-abilities)'}",
        f"- success ({'won' if suite.stop_stage >= 99 else f'reached stage {suite.stop_stage}'}): "
        f"**{ok}/{n}**",
        f"- won (the game's own ending; evals before 12-24 stopped at the big chest after Isaac "
        f"or Satan and called that success): {sum(bool(r.get('won')) for r in results)}/{n}",
        f"- final boss killed (won, or the big chest on stage {FINAL_STAGE} ignored him): "
        f"{sum(beat_final_boss(r) for r in results)}/{n}",
        f"- outcomes: {count_summary(r['outcome'] for r in results)}",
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


def count_summary(xs) -> str:
    d: dict[str, int] = {}
    for x in xs:
        d[x] = d.get(x, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(d.items()))


def _p90(xs: list[float]) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(0.9 * len(s)))] if s else 0.0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run the floor suite in the real game")
    p.add_argument("--suite", default=str(SUITES / "basement.toml"))
    p.add_argument("--harvest", type=int, default=0,
                   help="instead of evaluating, collect N seeds into the suite file")
    p.add_argument("--seeds", type=int, default=0, help="evaluate only the first N seeds")
    p.add_argument("--seeds-from", nargs="+", type=folder, default=[], metavar="RESULTS",
                   help="play the seeds of these earlier evals, in their order")
    p.add_argument("--except", nargs="+", type=folder, default=[], dest="skip_played",
                   metavar="RESULTS", help="with --seeds-from: leave out the seeds played here "
                                           "(to go on after an interrupted eval)")
    p.add_argument("--played", type=int, default=0, metavar="N",
                   help="N runs of this eval were played before it was interrupted: only for the "
                        "count on the screen (21/75)")
    p.add_argument("--arm", action="append", default=[], metavar="NAME=POLICY[+OPTION]",
                   help="repeat it: every arm plays every seed, in random order, each into its "
                        "own results dir. POLICY can be `scripted`; options: beams, "
                        "shield, release, sample, no-abilities, weigh-explore")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--game", dest="port", type=game_port, default=argparse.SUPPRESS,
                   metavar=CHOICES, help="which open copy of the game (docs/several-games.md)")
    p.add_argument("--no-log", action="store_true", help="don't log the session to data/eval")
    p.add_argument("--no-abilities", action="store_true",
                   help="no bombs, active items, cards, pills or errands (the bot before "
                        "S1-S9); with --arm, for every arm")
    p.add_argument("--weigh-explore", action="store_true",
                   help="see the rest of a floor only while a room is worth its health "
                        "(agent/exploring.py), not with 3+ hearts; with --arm, give it per arm")
    add_policy_args(p)
    args = p.parse_args(argv)
    if args.weigh_explore and (args.no_abilities or args.arm):
        p.error("--weigh-explore is part of the abilities; with --arm write NAME=POLICY"
                "+weigh-explore")
    if args.arm and (args.policy or args.harvest):
        p.error("--arm names its own policies: leave out --policy and --harvest")
    if args.skip_played and not args.seeds_from:
        p.error("--except goes with --seeds-from")
    if args.no_abilities:
        args.arm = [a if a.endswith("+no-abilities") else f"{a}+no-abilities" for a in args.arm]
    combat = combat_from_args(args)

    suite = Suite.load(args.suite)
    if args.seeds_from:
        gone = played_seeds(args.skip_played)
        suite.random_seeds = 0
        suite.seeds = [s for s in played_seeds(args.seeds_from)
                       if not any(same_seed(s, g) for g in gone)]
    if args.seeds:
        suite.seeds = suite.seeds[: args.seeds]
        if suite.random_seeds:
            suite.random_seeds = min(suite.random_seeds, args.seeds)
    if not args.harvest and not suite.seeds and not suite.random_seeds:
        p.error(f"{suite.path} has no seeds: run with --harvest 10 first")
    who = ((combat.name if combat else "scripted") + (NO_ABILITIES if args.no_abilities else "")
           + (WEIGH_EXPLORE if args.weigh_explore else ""))
    out_dir, stamp = None, time.strftime("%Y%m%d-%H%M%S") + S.port_tag(args.port)
    arms = make_arms(args.arm, stamp, suite=suite.name)
    for arm in arms:
        arm.out_dir.mkdir(parents=True, exist_ok=True)
        print(f"results -> {arm.out_dir}")
    if not args.harvest and not arms:
        out_dir = RESULTS / with_label(stamp, label(who, suite.name))
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"results -> {out_dir}")

    args.mode, args.out, args.delay_ms = "control", "data/eval", 0.0
    args.no_log = args.no_log or bool(args.harvest)
    args.session_label = label("-vs-".join(a.name for a in arms) or who, suite.name)
    agent = None if arms else AgentController("play", combat=combat,
                                              abilities=not args.no_abilities,
                                              weigh_explore=args.weigh_explore)
    serve(args, EvalController(suite, out_dir, harvest=args.harvest, agent=agent, arms=arms,
                               played=args.played, press=lambda: press_space(args.port)))


if __name__ == "__main__":
    main()
