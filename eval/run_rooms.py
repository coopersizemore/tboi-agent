"""Room eval in the real game: play a suite of one-room challenges back to back.

    python -m eval.run_rooms                      # the scripted bot plays eval/suites/rooms.toml
    python -m eval.run_rooms --human --suite eval/suites/rooms-train.toml   # you play (demos)
    python -m eval.run_rooms --only 5             # just the first 5 challenges
    python -m eval.run_rooms --policy runs/<run>/policy.npz   # a trained fighter (BC)
    python -m eval.run_rooms --repeat 3           # the whole suite 3 times (a full measurement)

Each challenge (eval/room_suite.py makes them): `restart 0`, `seed <seed>`,
`stage <n>`, `giveitem c<id>` for each item, `goto <room>`. Then the player
clears the room. It ends on: success (room cleared), death, timeout, the player
leaving the room, or setup trouble; then the next challenge starts by itself.

Bot mode logs to data/eval/<ts>/ and runs the scripted agent's `fight` task.
Human mode (`--human`) starts in record mode and logs to data/demos/<ts>/ (data/human/
on an eval suite, which must not become training data), so
`python -m train.dataset data/demos` picks the session up: setup steps happen
in a cleared room, which the dataset already drops. F5 still hands control to
the bot and back.
Both write eval/results/<ts>/{results.jsonl,summary.md}, which
`python -m eval.aggregate` pools and compares (challenge ids stand in for seeds).
`--repeat N` plays the suite N times back to back, each run into its own results
dir (aggregate and the dashboard treat them as separate runs), and prints the
aggregate command for all of them at the end. One run is too noisy to rank two
fighters: compare 3.

A gauntlet suite (`eval/suites/gauntlet.toml`, made by eval.gauntlet) strings its
challenges into runs of 8 rooms: only the first room starts a new run, so health and
items carry over, and a death ends that gauntlet. Compare two with eval.gauntlet.
Type `finish` to stop cleanly after the current challenge (or gauntlet).

In-game: F8 skips the current challenge, F7 retries it (human mode).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agent.controller import AgentController
from agent.damage import DamageLog
from agent.policy_combat import add_policy_args, combat_from_args
from agent.world import GRID_TRAPDOOR, parse_grid
from bridge import schema as S
from bridge.encode import ENTITY_FIREPLACE
from bridge.games import CHOICES, game_port
from bridge.server import Controller, serve
from eval.aggregate import UNSCORED
from eval.catalog import stage_command
from eval.run_eval import RESULTS, count_summary, same_seed
from eval.suite_id import fingerprint
from tools.names import label
from tools.provenance import git_rev

SUITES = Path(__file__).parent / "suites"
ROOM_DEBUG_IDX = -3          # GridRooms.ROOM_DEBUG_IDX: where `goto` puts the room
EMPTY_STEPS = 5              # clear this long after entering, never uncleared -> no enemies
NEXT_DELAY = 15              # steps (1 s) to show the result before the next restart
DESCENT_EMPTY_STEPS = 60     # after a trapdoor: 4 s for the boss to show up before "empty"
# A boss challenge that goes silent this long with no enemy HP left in the last obs: the
# win paused the game (The Lamb's "victory lap?" prompt freezes it at the kill, before the
# room reads clear). Scored as a win; `restart` is sent while paused (the mod reads it).
BOSS_WIN_STALL_S = 3.0
# Connected but no obs this long: the game is on the death screen, a prompt or paused (an
# eval before this one ended there). Start anyway: `restart` works from there.
INIT_STALL_S = 2.0
# The suite is over: `restart` leaves the game in a live run for the next eval, and
# "finished" is announced once it's live (a queue sends `quit` on it). Resent this often.
FINISH_RETRY_S = 5.0
FINISH_TRIES = 3
# A gauntlet room cleared with no health left: he may be dying (the game reports it about 2 s
# after the hit), or have been revived. Wait this long for one or the other.
DYING_STEPS = 60
STEER_DEADZONE = 6.0         # world units: walk straight on an axis once this close to it
SEED_TRIES = 2


@dataclass
class RoomSuite:
    path: Path
    name: str
    purpose: str
    character: int
    room_steps: int
    boss_steps: int
    enter_steps: int
    challenges: list[dict] = field(default_factory=list)
    fingerprint: str = ""     # of the whole suite, before --start/--only

    @classmethod
    def load(cls, path: Path | str) -> RoomSuite:
        path = Path(path)
        with open(path, "rb") as f:
            c = tomllib.load(f)
        if c.get("kind") != "rooms":
            raise SystemExit(f"{path} is not a room suite (kind = \"rooms\")")
        cs = list(c.get("challenge", []))
        return cls(path, c["name"], c.get("purpose", "eval"), int(c.get("character", 0)),
                   int(c["room_steps"]), int(c["boss_steps"]), int(c["enter_steps"]),
                   cs, fingerprint(cs))


class RoomEvalController(Controller):
    """Sets up each challenge, scores it, and moves on. The bot (or a trained
    policy, `agent`) plays in control mode; in record mode the human does."""

    def __init__(self, suite: RoomSuite, out_dir: Path | None, player: str = "bot",
                 agent: Controller | None = None, repeat: int = 1,
                 new_out_dir: Callable[[], Path] | None = None) -> None:
        """`repeat`: play the suite this many times; each run after the first writes to
        `new_out_dir()` (a fresh results dir)."""
        self.suite = suite
        self.out_dir = out_dir
        self.repeat = max(int(repeat), 1)
        self.run = 1
        self.new_out_dir = new_out_dir
        self.out_dirs: list[Path] = [out_dir] if out_dir else []
        self.player = player
        self.agent = agent or AgentController("fight", abilities=False)
        self.HOTKEYS = {"F8": "skip"} | ({"F7": "retry"} if player == "human" else {})
        self.results: list[dict] = []
        self.index = 0
        # init|restarting|seeding|staging|entering|running|next|finishing|done
        self.state = "init"
        self.finish_tries, self.finish_t = 0, 0.0
        self.gauntlet = ""             # the gauntlet still going: its next leg may start
        self.stopping = False          # `finish`: nothing new after this challenge
        self._rev: str | None = None   # git commit for summary.md, read once
        self.commands: list[str | dict] = []
        self.last_note = ""
        self._reset_challenge()

    def _reset_challenge(self) -> None:
        self.setup_steps = 0
        self.seed_tries = 0
        self.run_steps = 0
        self.next_steps = 0
        self.dying_steps = 0
        self.uncleared = False
        self.room_idx = ROOM_DEBUG_IDX   # the challenge's room; a trapdoor boss moves it
        self.foes_left = -1              # enemies with HP left in the last obs (-1: none seen)
        self.trapdoor: tuple[float, float] | None = None
        self.descended_at: int | None = None   # run step of the fall, at most one per challenge
        self.variant_ok: bool | None = None
        self.curses = 0
        self.control_steps = 0
        self.human_steps = 0
        self.health: dict = {}
        self.health_start: dict = {}
        self.damage = DamageLog()
        self.t0 = time.monotonic()

    @property
    def challenge(self) -> dict | None:
        cs = self.suite.challenges
        return cs[self.index] if self.index < len(cs) else None

    # ------------------------------------------------------------------ Controller

    def on_encoded(self, obs: dict) -> None:
        self.agent.on_encoded(obs)

    @property
    def low_level(self) -> str:
        return getattr(self.agent, "low_level", "scripted")

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        self._on_obs(msg, control=True)
        if self.state == "running" and self.trapdoor is not None:
            return self._steer(msg.get("player", {}), self.trapdoor), 0
        if self.state == "running":
            return self.agent.act(msg, step)
        return 0, 0

    def presses(self) -> list[str]:
        return self.agent.presses() if self.state == "running" and self.trapdoor is None else []

    def decisions(self) -> list[dict]:
        return self.agent.decisions()

    def observe(self, msg: dict) -> None:
        self._on_obs(msg, control=False)     # first: a room start resets the agent
        self.agent.observe(msg)              # the agent watches you, so F5 can hand over

    def on_event(self, msg: dict) -> None:
        name = msg.get("name")
        if self.state == "running":
            self.agent.on_event(msg)
            if name == "damage":
                self.damage.record(msg, str(msg.get("tier", "human")), 1)
        c = self.challenge
        if name == "game_started" and not msg.get("continued"):
            seed = str(msg.get("seed", ""))
            if self.state == "restarting":
                self._set("seeding")
                self.commands.append(f"seed {c['seed']}")
            elif self.state == "seeding":
                if same_seed(seed, c["seed"]):
                    self._set("staging")
                    self.commands.append(stage_command(c["stage"], c.get("stage_type", 0)))
                elif self.seed_tries < SEED_TRIES:
                    self.seed_tries += 1
                    print(f"got seed {seed!r}, wanted {c['seed']!r}; retrying")
                    self.commands.append(f"seed {c['seed']}")
                else:
                    self._finish("setup_failed")
            elif self.state == "finishing":
                self._announce_done()
        elif name == "new_level" and self.state == "staging":
            if (int(msg.get("stage", 0)) == int(c["stage"])
                    and int(msg.get("stage_type", 0)) == int(c.get("stage_type", 0))):
                self._set("entering")
                self.commands.extend(f"giveitem c{i}" for i in c["items"])
                self.commands.append(f"goto {c['goto']}")
        elif name == "game_end" and self.state in ("entering", "running"):
            self._finish("death" if msg.get("gameover", True) else "ended")
        elif name == "game_end" and msg.get("gameover", True) and c and (
                self.state == "next" or (self.state == "staging" and int(c.get("leg", 1)) > 1)):
            # Died after the room was scored (logged: his last half heart went as it cleared).
            # No obs come from the death screen, so move on now.
            if self.gauntlet and c.get("gauntlet") == self.gauntlet:
                self._reset_challenge()
                self._finish("death")       # the run is over: the next leg can't be played
            else:
                self._start_next()

    def on_stall(self, seconds: float) -> None:
        if self.state == "init" and seconds >= INIT_STALL_S:
            print(f"the game sent no obs for {seconds:.1f} s (death screen, prompt or paused): "
                  "restarting it")
            self._start_next()
            return
        if self.state == "finishing":
            self._finish_check()
            return
        c = self.challenge
        if (self.state == "running" and c and c["boss"] and self.uncleared
                and self.foes_left == 0 and seconds >= BOSS_WIN_STALL_S):
            print(f"{c['id']}: the game paused with the boss dead (an ending's prompt): "
                  "scored a win, restarting")
            self._finish("success")

    def take_commands(self) -> list[str | dict]:
        out, self.commands = self.commands, []
        return out

    def user_command(self, line: str) -> bool:
        cmd = line.strip()
        if cmd in ("skip", "retry"):
            if self.state in ("init", "finishing", "done"):
                print(f"{cmd}: no challenge in progress ({self.state})")
            elif self.state == "next":
                self._start_next()      # between challenges: just don't wait
            elif cmd == "skip":
                self._finish("skipped")
            else:
                self._record("retried")
                self._start_next()
            return True
        if cmd == "finish":
            self.stopping = True
            if self.state in ("restarting", "seeding"):    # nothing of it played yet
                print("stopping here")
                self.repeat = self.run
                self._done()
            elif self.state not in ("finishing", "done"):
                print("stopping after this " + ("gauntlet" if self.gauntlet else "challenge"))
            return True
        return self.agent.user_command(line)

    def status(self) -> str:
        c = self.challenge
        if self.state == "finishing":
            return f"suite over ({self._tally()}): restarting the game for the next eval"
        if self.state == "done":
            runs = f"{self.repeat} runs, last " if self.repeat > 1 else ""
            return (f"ROOM EVAL FINISHED ({runs}{len(self.results)}): {self._tally()}. "
                    "Type `quit` in the terminal.")
        if c is None:
            return self.state
        kind = "BOSS" if c["boss"] else "room"
        run = f"run {self.run}/{self.repeat} " if self.repeat > 1 else ""
        s = (f"{run}{c['id']} {self.index + 1}/{len(self.suite.challenges)} {kind} "
             f"depth {c['depth']} "
             f"{c['goto']} items {len(c['items'])} | {self.state}")
        if self.state == "running":
            s += f" {self.run_steps // 15}s hits {self.damage.total}"
            if self.control_steps:
                s += " | " + self.agent.status()
        if self.results:
            s += f" | {self._tally()}"
        return s

    def debug(self) -> dict | None:
        if self.state == "running":
            return self.agent.debug()
        return {"room_eval": self.state}

    # ------------------------------------------------------------------ flow

    def _set(self, state: str) -> None:
        self.state = state
        self.setup_steps = 0

    def _on_obs(self, msg: dict, control: bool) -> None:
        room = msg.get("room", {})
        if self.state == "init":        # first obs: a run is in progress, commands work
            self._start_next()
            return
        if self.state == "finishing":
            self._finish_check()
            return
        if self.state == "next":
            self.next_steps += 1
            if self.next_steps >= NEXT_DELAY:
                self._start_next()
            return
        if self.state in ("restarting", "seeding", "staging", "entering"):
            self.setup_steps += 1
            if self.state == "entering" and int(room.get("idx", 0)) == ROOM_DEBUG_IDX:
                c = self.challenge
                self.variant_ok = int(room.get("variant", -1)) == int(c["variant"])
                if not self.variant_ok:
                    print(f"WARNING: {c['id']} `goto {c['goto']}` loaded variant "
                          f"{room.get('variant')}, expected {c['variant']}")
                self.curses = int(room.get("curses", 0))
                self.state = "running"
                self.run_steps = 0
                if hasattr(self.agent, "reset"):
                    self.agent.reset()
                self.t0 = time.monotonic()   # and score this obs as the room's first step
            elif self.setup_steps > self.suite.enter_steps:
                self._finish("setup_failed")
                return
            else:
                return
        if self.state != "running":
            return
        self.run_steps += 1
        if control:
            self.control_steps += 1
        else:
            self.human_steps += 1
        p = msg.get("player", {})
        self.health = {k: p.get(k) for k in ("hearts", "max_hearts", "soul")}
        self.health_start = self.health_start or self.health
        self.foes_left = sum(1 for n in msg.get("npcs", [])
                             if n.get("active") and float(n.get("max_hp", 0)) > 0
                             and float(n.get("hp", 0)) > 0 and int(n.get("type", 0)) < 1000
                             and int(n.get("type", 0)) != ENTITY_FIREPLACE)
        c = self.challenge
        limit = self.suite.boss_steps if c["boss"] else self.suite.room_steps
        idx = int(room.get("idx", ROOM_DEBUG_IDX))
        if idx != self.room_idx and self.trapdoor is not None:
            # Fell through the trapdoor: the fight is in this room (Mother, Corpse II).
            print(f"{c['id']}: through the trapdoor into room {idx}")
            self.room_idx, self.trapdoor, self.descended_at = idx, None, self.run_steps
            if hasattr(self.agent, "reset"):
                self.agent.reset()
        elif idx != self.room_idx:
            self._finish("left")
        elif self.trapdoor is not None:
            if self.run_steps >= limit:
                self._finish("timeout")
        elif not room.get("clear"):
            self.uncleared = True
            if self.run_steps >= limit:
                self._finish("timeout")
        elif self.uncleared:
            if (self.gauntlet and self.dying_steps < DYING_STEPS
                    and not any(p.get(k) for k in ("hearts", "soul", "bone"))):
                self.dying_steps += 1
                return
            self._finish("success")
        elif (c["boss"] and self.descended_at is None
              and (spot := self._trapdoor(room)) is not None):
            self.trapdoor = spot         # the boss waits below: walk into the hole first
        elif self.descended_at is None and self.run_steps >= EMPTY_STEPS:
            self._finish("empty")
        elif self.descended_at is not None and (
                self.run_steps - self.descended_at >= DESCENT_EMPTY_STEPS):
            self._finish("empty")

    @staticmethod
    def _trapdoor(room: dict) -> tuple[float, float] | None:
        grid = parse_grid(room)
        tiles = grid.tiles_of_type(GRID_TRAPDOOR) if grid is not None else []
        return grid.center(*tiles[0]) if tiles else None

    @staticmethod
    def _steer(player: dict, target: tuple[float, float]) -> int:
        dx = target[0] - float(player.get("x", target[0]))
        dy = target[1] - float(player.get("y", target[1]))
        sx = 0 if abs(dx) < STEER_DEADZONE else (1 if dx > 0 else -1)
        sy = 0 if abs(dy) < STEER_DEADZONE else (1 if dy > 0 else -1)
        return S.MOVE_VEC.index((sx, sy))

    def _start_next(self) -> None:
        self._reset_challenge()
        while (c := self.challenge) and int(c.get("leg", 1)) > 1:
            if c["gauntlet"] == self.gauntlet:     # same run: health and items stay
                self._set("staging")
                self.commands.append(stage_command(c["stage"], c.get("stage_type", 0)))
                return
            self.index += 1                        # that gauntlet is over
        if self.challenge is None or self.stopping:
            self.repeat = self.run if self.stopping else self.repeat
            self._done()
            return
        self.gauntlet = str(self.challenge.get("gauntlet", ""))
        self._set("restarting")
        self.commands.append(f"restart {self.suite.character}")

    def _finish(self, outcome: str) -> None:
        boss_win = outcome == "success" and bool((self.challenge or {}).get("boss"))
        self._record(outcome)
        self.index += 1
        if outcome not in ("success", "empty"):
            self.gauntlet = ""
        # Obs may stop at once: the death screen, or a final boss's ending (The Lamb's
        # "victory lap?" prompt pauses the game, and the mod with it, until a key is pressed).
        if outcome in ("death", "ended", "setup_failed") or boss_win:
            self._start_next()
        else:
            self.state, self.next_steps = "next", 0

    def _record(self, outcome: str) -> None:
        c = self.challenge
        counts = getattr(getattr(self.agent, "room", None), "counts", {})
        if not self.control_steps:
            counts = {}
        r = {
            "seed": c["id"], "challenge": c["id"], "suite": self.suite.name,
            "suite_fp": self.suite.fingerprint, "outcome": outcome, "player": self.player,
            "low_level": self.low_level, "run": self.run,
            "boss": c["boss"], "depth": c["depth"], "stage_reached": c["stage"],
            "stage_type": int(c.get("stage_type", 0)),
            "goto": c["goto"], "run_seed": c["seed"], "items": c["items"],
            "variant_ok": self.variant_ok, "curses": self.curses,
            "steps": self.run_steps, "control_steps": self.control_steps,
            "human_steps": self.human_steps,
            "wall_s": round(time.monotonic() - self.t0, 1),
            "hits": dict(self.damage.hits), "hits_total": self.damage.total,
            "hits_per_room": self.damage.total, "rooms_entered": 1, "floors_cleared": 0,
            "intentional_hits": self.damage.intentional, "machine_hits": self.damage.machine,
            "half_hearts_lost": self.damage.half_hearts, "health_end": self.health,
            "counts": {k: v for k, v in counts.items() if v},
        }
        if c.get("gauntlet"):
            r |= {"gauntlet": c["gauntlet"], "leg": c["leg"], "health_start": self.health_start}
        self.results.append(r)
        print(f"--- {c['id']} {outcome}: {'boss' if c['boss'] else 'room'} depth {c['depth']} "
              f"{c['goto']}, hits {r['hits_total']}, {r['steps'] // 15} s")
        if self.out_dir:
            with open(self.out_dir / "results.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
            self._write_summary()   # after every challenge, so a stopped suite keeps one

    def _write_summary(self) -> str:
        if self._rev is None:
            self._rev = git_rev()
        text = summarize(self.results, self.suite, self.player, rev=self._rev,
                         low_level=self.low_level)
        (self.out_dir / "summary.md").write_text(text, encoding="utf-8")
        return text

    def _tally(self) -> str:
        ok = sum(r["outcome"] == "success" for r in self.results)
        return f"cleared {ok}/{len(self.results)}"

    def _done(self) -> None:
        if self.results and self.out_dir:
            print(self._write_summary())
            print(f"results in {self.out_dir}")
        if self.run < self.repeat:
            print(f"--- run {self.run}/{self.repeat} finished: {self._tally()}; "
                  f"starting run {self.run + 1}")
            self.run += 1
            if self.out_dir and self.new_out_dir:
                self.out_dir = self.new_out_dir()
                self.out_dirs.append(self.out_dir)
                print(f"results -> {self.out_dir}")
            self.results, self.index = [], 0
            self._start_next()
            return
        # Leave the game in a live run: after a death on the last challenge it would sit on
        # the death screen, and the next eval's bridge couldn't reach a mod older than 0.3.3.
        # "finished" (a queue's cue to send `quit`) waits for the new run to start: a `quit`
        # right after the restart closed the socket before the mod had read it.
        self.state = "finishing"
        self.finish_tries = 0
        self._send_finish_restart()

    def _send_finish_restart(self) -> None:
        self.finish_tries += 1
        self.finish_t = time.monotonic()
        self.commands.append(f"restart {self.suite.character}")

    def _finish_check(self) -> None:
        if time.monotonic() - self.finish_t < FINISH_RETRY_S:
            return
        if self.finish_tries < FINISH_TRIES:
            print(f"no new run {FINISH_RETRY_S:.0f} s after `restart`; sending it again")
            self._send_finish_restart()
        else:
            print(f"WARNING: the game didn't restart after {FINISH_TRIES} tries; "
                  "check it before the next eval")
            self._announce_done()

    def _announce_done(self) -> None:
        self.state = "done"
        if len(self.out_dirs) > 1:
            dirs = " ".join(d.as_posix() for d in self.out_dirs)
            print(f"all {len(self.out_dirs)} runs: {dirs}")
            print(f"pool them:   python -m eval.aggregate {dirs}")
            base = {"rooms": "rooms-scripted"}.get(self.suite.name)
            if base:
                print(f"vs scripted: python -m eval.aggregate eval/baselines/{base}/2* "
                      f"--vs {dirs}")
        print("room eval finished: type `quit`")


def summarize(results: list[dict], suite: RoomSuite, player: str, rev: str | None = None,
              low_level: str = "scripted") -> str:
    scored = [r for r in results if r["outcome"] not in UNSCORED]
    normal = [r for r in scored if not r["boss"]]
    boss = [r for r in scored if r["boss"]]
    lines = [
        f"# Room eval: {suite.name} ({player})",
        "",
        f"- suite `{suite.name}` (fingerprint `{suite.fingerprint}`)",
        f"- commit `{rev or git_rev()}`, schema v{S.SCHEMA_VERSION}",
        f"- fighter (low level, when the bot plays): {low_level}",
        f"- challenges played: {len(results)}/{len(suite.challenges)}",
        f"- cleared: **{_ok(scored)}/{len(scored)}** "
        f"(normal {_ok(normal)}/{len(normal)}, boss {_ok(boss)}/{len(boss)})",
    ]
    for d in sorted({r["depth"] for r in scored}):
        rs = [r for r in scored if r["depth"] == d]
        if rs:
            lines.append(f"- depth {d}: {_ok(rs)}/{len(rs)}, hits per room "
                         f"{statistics.mean(r['hits_total'] for r in rs):.2f}")
    lines += [
        f"- outcomes: {count_summary(r['outcome'] for r in results)}",
        "- not scored: empty (no enemies), setup_failed, retried",
        f"- goto variant mismatches: {sum(r['variant_ok'] is False for r in results)}",
    ]
    assisted = [r for r in results if player == "bot" and r.get("human_steps")]
    if assisted:
        lines.append(f"- **assisted** (takeover or F5): {len(assisted)} challenges, "
                     f"{sum(r['human_steps'] for r in assisted)} human steps; "
                     "not a measurement of the bot")
    lines += [
        "",
        "| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['challenge']} | {'boss' if r['boss'] else 'room'} | {r['depth']} | "
                     f"`{r['goto']}` | {r['outcome']} | {r['hits_total']} | "
                     f"{r['half_hearts_lost']:g} | {r['steps'] / 15:.0f} |")
    return "\n".join(lines) + "\n"


def _ok(rs: list[dict]) -> int:
    return sum(r["outcome"] == "success" for r in rs)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Play a room-eval suite in the real game")
    p.add_argument("--suite", default=str(SUITES / "rooms.toml"))
    p.add_argument("--human", action="store_true",
                   help="you play (record mode); the session is logged to data/demos for BC")
    p.add_argument("--only", type=int, default=0, help="play only the first N challenges")
    p.add_argument("--start", type=int, default=1, help="start at challenge number N (1-based)")
    p.add_argument("--repeat", type=int, default=1,
                   help="play the suite N times back to back, each into its own results dir")
    p.add_argument("--takeover", action="store_true",
                   help="DAgger: the bot plays, any move/shoot key you press overrides it; "
                        "logged to data/takeover as corrections. Train suites only")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--game", dest="port", type=game_port, default=argparse.SUPPRESS,
                   metavar=CHOICES, help="which open copy of the game (docs/several-games.md)")
    p.add_argument("--no-log", action="store_true", help="don't log the session")
    add_policy_args(p)
    args = p.parse_args(argv)
    combat = combat_from_args(args)

    suite = RoomSuite.load(args.suite)
    suite.challenges = suite.challenges[args.start - 1:]
    if args.only:
        suite.challenges = suite.challenges[: args.only]
    if not suite.challenges:
        p.error(f"{suite.path} has no challenges")
    player = "human" if args.human else "bot"
    measuring = args.human and suite.purpose == "eval"      # you as the yardstick, not demos
    if measuring:
        print(f"{suite.path.name} is an eval suite: your play is logged to data/human, which no "
              "training dataset reads. For demos use a train suite.")
    if args.takeover and args.human:
        p.error("--takeover is for the bot playing; --human is you playing all of it")
    if args.takeover and suite.purpose == "eval":
        p.error(f"{suite.path.name} is an EVAL suite: corrections on it would leak into the "
                "eval, and assisted results aren't a measurement. Use a train suite "
                "(eval/suites/rooms-train.toml).")
    if args.repeat < 1:
        p.error("--repeat must be at least 1")
    who = "human" if args.human else combat.name if combat else "scripted"
    args.session_label = label(who + ("-takeover" if args.takeover else ""), suite.name)
    suffix = f"-{args.session_label}"
    out_dir = new_results_dir(suffix, port=args.port)
    runs = f" x {args.repeat} runs" if args.repeat > 1 else ""
    print(f"{len(suite.challenges)} challenges from {suite.path} ({player}){runs}; "
          f"results -> {out_dir}")

    args.mode = "record" if args.human else "control"
    args.out = ("data/human" if measuring else "data/demos" if args.human
                else "data/takeover" if args.takeover else "data/eval")
    args.delay_ms = 0.0
    agent = AgentController("fight", combat=combat, abilities=False)
    serve(args, RoomEvalController(suite, out_dir, player, agent=agent, repeat=args.repeat,
                                   new_out_dir=lambda: new_results_dir(suffix, port=args.port)))


def new_results_dir(suffix: str, root: Path = RESULTS, port: int = S.DEFAULT_PORT) -> Path:
    """eval/results/<timestamp>[-p<port>]<suffix>, made unique if a run ended within the same
    second."""
    base = time.strftime("%Y%m%d-%H%M%S") + S.port_tag(port)
    d, n = root / (base + suffix), 2
    while d.exists():
        d, n = root / f"{base}-{n}{suffix}", n + 1
    d.mkdir(parents=True)
    return d


if __name__ == "__main__":
    main()
