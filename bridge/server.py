"""Bridge server: talks to the mod, encodes observations, logs demos (SPEC §6).

    python -m bridge.server --mode record                 # you play; demos are logged
    python -m bridge.server --mode control --pattern square

In-game: F5 toggles record/control; F6-F8 are set by the controller
(patterns here, tasks for the agent). The state is drawn on screen.

Takeover (DAgger, SPEC §5.1/§12.4): with `--takeover` (agent.run, eval.run_rooms)
or `takeover on` typed here, the agent plays in control mode but
any movement or shoot key you press overrides it. You keep control for
TAKEOVER_HOLD steps (~0.5 s) after you release every key, so a short pause to
stand still is still yours. Those steps are logged as corrections
(`takeover: true` on the act and the step) and train.dataset keeps them as
labels. With mod >= 0.3.6 your keys reach the game directly while you have control;
older mods replay them from the acts, up to 0.1 s late.

Type into this terminal while it runs:
    mode [record|control]   (no argument toggles)
    takeover [on|off]       (no argument toggles)
    pattern still|square|spin|random
    quit
    <anything else>    run it as a game console command (e.g. `goto s.boss.1010`)

Every session is written to data/demos/<timestamp>/ (see bridge/logger.py).
Replay one with:  python -m tools.replay data/demos/<timestamp>
"""

from __future__ import annotations

import argparse
import queue
import random
import socket
import sys
import threading
import time
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from bridge import schema as S
from bridge.encode import Encoder
from bridge.games import CHOICES, game_port
from bridge.logger import DemoLogger
from bridge.wire import LineConn
from tools.names import with_label

PATTERNS = ("still", "square", "spin", "random")
STALL_SECONDS = 2.0
# Steps the human keeps control after releasing every key in takeover (8 steps = 16
# updates, ~0.5 s): long enough to stand still on purpose, short enough that the
# agent is back before the next threat.
TAKEOVER_HOLD = 8


class ProtocolError(Exception):
    pass


def event_effects(msg: dict) -> tuple[bool, bool]:
    """(starts a new episode, resets the encoder) for an `event` message.

    Shared with tools/reencode.py so re-encoded sessions match live ones.
    """
    name = msg.get("name")
    new_episode = name == "game_started" and not msg.get("continued")
    reset_encoder = name in ("game_started", "new_level")
    return new_episode, reset_encoder


class Controller:
    """What the bridge asks of whatever drives the player in control mode.

    The scripted agent (agent/controller.py) and the eval harness implement it;
    PatternController is the minimal one.
    """

    # In-game hotkeys (F6-F8; F5 always toggles record/control) -> a terminal command.
    HOTKEYS: dict[str, str] = {}

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        """(move, shoot) for one raw `obs` message."""
        return 0, 0

    def observe(self, msg: dict) -> None:
        """Called for every `obs` in record mode (the human plays; `act` isn't called)."""

    def on_encoded(self, obs: dict) -> None:
        """The encoded observation of every `obs` message (both modes), just before
        `act` or `observe` gets the raw one. Encoded with the previous step's
        action, exactly as the demos and the BC dataset are."""

    def on_event(self, msg: dict) -> None:
        """Called for every `event` message (damage, new_room, game_started, ...)."""

    def on_stall(self, seconds: float) -> None:
        """No message from the mod for `seconds` (> STALL_SECONDS): paused, a menu or an
        ending's prompt. Called on every idle poll while it lasts; commands queued here
        are sent at once (the mod reads them while paused, in MC_POST_RENDER)."""

    def take_commands(self) -> list[str | dict]:
        """Commands for the game (sent with the next reply): a string is a console
        command; a dict {"name": ..., "args": {...}} is a mod command (e.g. catalog)."""
        return []

    def presses(self) -> list[str]:
        """Buttons to press once with the last act: "bomb", "item", "pillcard" (mod 0.4+)."""
        return []

    def decisions(self) -> list[dict]:
        """Strategic decisions since the last call, for the session's decisions.jsonl."""
        return []

    def user_command(self, line: str) -> bool:
        """Handle a line typed into the terminal; False if it isn't ours."""
        return False

    def status(self) -> str | None:
        """Short text for the once-a-second report line."""
        return None

    def debug(self) -> dict | None:
        """What the controller was doing for the last act (logged with it, for audits)."""
        return None


class PatternController(Controller):
    """Fixed movement patterns for testing input injection (no learning)."""

    HOTKEYS = {"F6": "pattern square", "F7": "pattern random", "F8": "pattern still"}

    def __init__(self, pattern: str = "square", seed: int = 0):
        self.pattern = pattern
        self.rng = random.Random(seed)
        self._held = (0, 0)

    def user_command(self, line: str) -> bool:
        head, _, rest = line.partition(" ")
        if head != "pattern":
            return False
        if rest in PATTERNS:
            self.pattern = rest
            print(f"pattern -> {rest}")
        else:
            print(f"usage: pattern {'|'.join(PATTERNS)}")
        return True

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        if self.pattern == "still":
            return 0, 0
        if self.pattern == "square":
            moves = (S.MOVE.index("N"), S.MOVE.index("E"), S.MOVE.index("S"), S.MOVE.index("W"))
            return moves[(step // 15) % 4], 1 + (step // 10) % 4
        if self.pattern == "spin":
            return 0, 1 + step % 4
        if self.pattern == "random":
            if step % 5 == 0:
                self._held = (self.rng.randrange(S.N_MOVE), self.rng.randrange(S.N_SHOOT))
            return self._held
        raise ValueError(self.pattern)


@dataclass
class Stats:
    t0: float = field(default_factory=time.monotonic)
    first_frame: int | None = None
    last_frame: int | None = None
    steps: int = 0
    timeouts: int = 0
    wait_ms: list[float] = field(default_factory=list)
    build_ms: list[float] = field(default_factory=list)
    encode_ms: list[float] = field(default_factory=list)
    lua_ms: list[float] = field(default_factory=list)      # mod 0.3.1+: our callbacks per step
    send_ms: list[float] = field(default_factory=list)     # mod 0.3.1+: JSON encode + send
    render_max_ms: float = 0.0                             # mod 0.3.1+: longest render frame
    slow_frames: int = 0                                   # mod 0.3.1+: render frames > 25 ms
    overflow: Counter = field(default_factory=Counter)
    truncated: Counter = field(default_factory=Counter)
    grid_missing: int = 0
    max_enemies: int = 0
    max_projectiles: int = 0

    def report(self, now: float) -> str:
        dt = max(now - self.t0, 1e-6)
        ups = 0.0
        if self.first_frame is not None and self.last_frame is not None:
            ups = max(self.last_frame - self.first_frame, 0) / dt
        parts = [f"updates/s {ups:4.1f}", f"steps/s {self.steps / dt:4.1f}"]
        if self.build_ms:
            parts.append(f"lua build p95 {_p95(self.build_ms):4.1f}ms")
        if self.encode_ms:
            parts.append(f"encode p95 {_p95(self.encode_ms):4.1f}ms")
        if self.wait_ms:
            parts.append(f"lockstep wait p95 {_p95(self.wait_ms):4.1f}ms")
        if self.lua_ms:
            parts.append(f"mod lua p95 {_p95(self.lua_ms):4.1f}ms (send {_p95(self.send_ms):4.1f})"
                         f" | slow frames {self.slow_frames} max {self.render_max_ms:4.0f}ms")
        parts.append(f"enemies<= {self.max_enemies} proj<= {self.max_projectiles}")
        if self.timeouts:
            parts.append(f"TIMEOUTS {self.timeouts}")
        if self.overflow:
            parts.append("overflow " + ",".join(f"{k}:{v}" for k, v in self.overflow.items()))
        if self.truncated:
            parts.append("lua-capped " + ",".join(f"{k}:{v}" for k, v in self.truncated.items()))
        if self.grid_missing:
            parts.append(f"GRID MISSING {self.grid_missing}")
        return " | ".join(parts)


def _p95(xs: list[float]) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(0.95 * len(s)))]


SUITES_DIR = Path(__file__).resolve().parents[1] / "eval" / "suites"


def eval_seeds(suites_dir: Path | str = SUITES_DIR) -> dict[str, str]:
    """Seed string -> suite name, for every eval suite (to keep demos off them)."""
    out: dict[str, str] = {}
    for path in sorted(Path(suites_dir).glob("*.toml")):
        with open(path, "rb") as f:
            suite = tomllib.load(f)
        for seed in suite.get("seeds", []):
            out.setdefault(str(seed).upper(), str(suite.get("name", path.stem)))  # first suite wins
    return out


class Bridge:
    """Protocol handling without sockets, so tests can drive it directly."""

    def __init__(self, mode: str = "record", controller: Controller | None = None,
                 logger: DemoLogger | None = None, delay_ms: float = 0.0,
                 guard_seeds: dict[str, str] | None = None, takeover: bool = False):
        self.mode = mode
        # Takeover armed: in control mode the human's keys override the agent.
        self.takeover = takeover
        self._hold = 0                 # key-free steps the human still owns
        self._human_acting = False     # the human acted on the last control step
        self.takeover_steps = 0
        self.quiet = False                 # no status line in the terminal, to type in peace
        # Eval seeds that demos must not be recorded on (no train/eval leakage).
        self.guard_seeds = guard_seeds or {}
        self.eval_seed_hit: str | None = None
        self.controller = controller or PatternController()
        self.logger = logger
        self.delay_ms = delay_ms
        self.encoder = Encoder()
        self.pending: list[dict] = []
        self.stats = Stats()
        self.episode = 0
        self.prev_action = (0, 0)
        self.hello: dict | None = None
        self.shown = ""

    def toggle_mode(self) -> None:
        self.mode = "record" if self.mode == "control" else "control"
        self.queue_cmd("mode", mode=self.mode)

    def set_takeover(self, on: bool) -> None:
        self.takeover = on
        self._hold, self._human_acting = 0, False
        self.show_status()

    @property
    def human_owns(self) -> bool:
        """The human acted on the last control step (a takeover override): hits taken
        until the next step are theirs."""
        return self.takeover and self._human_acting

    def _takeover_step(self, human: int) -> bool:
        """Advance the takeover state for one control-mode obs; True if the human acts.
        A key press gives the human this step and the next TAKEOVER_HOLD key-free ones."""
        if not self.takeover:
            return False
        was = self._human_acting
        if human:
            self._hold = TAKEOVER_HOLD
            self._human_acting = True
        elif self._hold:
            self._hold -= 1
            self._human_acting = True
        else:
            self._human_acting = False
        if self._human_acting != was:
            self.show_status()          # flip the on-screen label right away
        return self._human_acting

    def hotkey(self, key: str) -> str:
        """Run an in-game hotkey; returns what it did."""
        if key == "F5":
            self.toggle_mode()
            return f"mode -> {self.mode}"
        line = self.controller.HOTKEYS.get(key)
        if not line:
            bound = ", ".join(f"{k} {v}" for k, v in self.controller.HOTKEYS.items())
            return f"not bound here (F5 mode{', ' + bound if bound else ''})"
        if not self.controller.user_command(line):
            return f"`{line}` was not accepted"
        return line

    def show_status(self) -> None:
        """Send a one-line status for the mod to draw in-game (only when it changed)."""
        keys = " ".join(f"{k}:{v.split()[-1]}" for k, v in self.controller.HOTKEYS.items())
        label = self.mode
        if self.takeover and self.mode == "control":
            label = "control+takeover: YOU" if self.human_owns else "control+takeover"
        text = f"[{label}] {self.controller.status() or ''}  (F5:mode {keys})".strip()
        if self.eval_seed_hit:
            text = f"EVAL SEED {self.eval_seed_hit}: restart on a random seed! {text}"
        if text != self.shown:
            self.shown = text
            self.queue_cmd("show", text=text)

    def queue_cmd(self, name: str, **args) -> None:
        self.pending.append({"v": S.SCHEMA_VERSION, "t": "cmd", "name": name, "args": args})

    def take_pending(self) -> list[dict]:
        out, self.pending = self.pending, []
        return out

    def _queue_controller_commands(self) -> None:
        for command in self.controller.take_commands():
            if isinstance(command, dict):
                self.queue_cmd(command["name"], **command.get("args", {}))
            else:
                self.queue_cmd("exec", command=command)

    def on_stall(self, seconds: float) -> None:
        self.controller.on_stall(seconds)
        self._queue_controller_commands()

    def handle(self, msg: dict) -> tuple[list[dict], list[str]]:
        """Process one message from the mod. Returns (replies, lines to print)."""
        self._wall = time.time()   # one timestamp for the raw record and the step
        if self.logger:
            self.logger.log_msg("in", msg, self._wall)
        t = msg.get("t")
        out: list[dict] = []
        notes: list[str] = []

        if t == "hello":
            self.hello = msg
            notes.append("hello: " + ", ".join(f"{k}={v}" for k, v in msg.items() if k != "t"))
            if msg.get("v") not in S.MOD_SCHEMA_OK:
                raise ProtocolError(f"schema mismatch: mod v={msg.get('v')}, "
                                    f"bridge v={S.SCHEMA_VERSION}. Update mod/main.lua or "
                                    "bridge/schema.py so they match.")
            self.encoder.reset()
            self.queue_cmd("mode", mode=self.mode)
        elif t == "event":
            name = msg.get("name")
            new_episode, reset_encoder = event_effects(msg)
            if new_episode:
                self.episode += 1
                self.prev_action = (0, 0)
            if name == "game_started":
                suite = self.guard_seeds.get(str(msg.get("seed", "")).upper())
                self.eval_seed_hit = f"{msg.get('seed')} ({suite})" if suite else None
                if suite:
                    notes.append(f"WARNING: seed {self.eval_seed_hit} is an EVAL seed. "
                                 "Don't record demos on it: restart with a random seed.")
                    self.show_status()
            if reset_encoder:
                self.encoder.reset()
            if name == "damage" and self.human_owns:
                # The mod tags every control-mode hit "low"; this one was the human's.
                # (The raw log above keeps the mod's message as received.)
                msg = {**msg, "tier": "human", "takeover": True}
            self.controller.on_event(msg)
            if name == "hotkey":
                notes.append(f"hotkey {msg.get('key')}: {self.hotkey(str(msg.get('key')))}")
                self.show_status()
            elif name != "mode" and not str(name).startswith("catalog_"):  # dumps: too long
                notes.append(f"event {name}: " + ", ".join(
                    f"{k}={v}" for k, v in msg.items() if k not in ("t", "v", "name")))
        elif t == "obs":
            act = self._on_obs(msg)
            self._queue_controller_commands()
            out.extend(self.take_pending())   # record mode too: no act, but commands go out
            if act is not None:
                out.append(act)
        else:
            notes.append(f"unexpected message: {msg}")

        if t != "obs":
            self._queue_controller_commands()
            out.extend(self.take_pending())
        if self.logger:
            for r in out:
                self.logger.log_msg("out", r)
        return out, notes

    def _on_obs(self, msg: dict) -> dict | None:
        st = self.stats
        frame = msg.get("frame")
        if isinstance(frame, int):
            if st.first_frame is None:
                st.first_frame = frame
            st.last_frame = frame
        st.steps += 1
        st.build_ms.append(float(msg.get("build_ms", 0)))
        if "lua_ms" in msg:
            st.lua_ms.append(float(msg["lua_ms"]))
            st.send_ms.append(float(msg.get("send_ms", 0)))
            st.render_max_ms = max(st.render_max_ms, float(msg.get("render_max_ms", 0)))
            st.slow_frames += int(msg.get("slow_frames", 0))
        if msg.get("timeout"):
            st.timeouts += 1

        t0 = time.perf_counter()
        obs, info = self.encoder.encode(msg, self.prev_action)
        st.encode_ms.append((time.perf_counter() - t0) * 1000)
        st.overflow.update(info.overflow)
        st.truncated.update(info.truncated)
        st.grid_missing += info.grid_missing
        st.max_enemies = max(st.max_enemies, int(obs["enemies_mask"].sum()))
        st.max_projectiles = max(st.max_projectiles, int(obs["projectiles_mask"].sum()))

        self.controller.on_encoded(obs)
        control = msg.get("mode") == "control"
        human = int(msg.get("human", 0))
        taking = False
        if control:
            st.wait_ms.append(float(msg.get("wait_ms", 0)))
            taking = self._takeover_step(human)
        else:
            self._hold, self._human_acting = 0, False
        if control and not taking:
            move, shoot = self.controller.act(msg, int(msg.get("step", st.steps)))
        else:
            # The human plays: record mode, or a takeover override. The controller
            # watches (as in record mode) so it can carry on when control comes back.
            move, shoot = S.input_bits_to_action(human)
            self.controller.observe(msg)
            self.takeover_steps += taking

        for line in self.controller.decisions():
            if self.logger:
                self.logger.log_decision({**line, "frame": frame, "step": msg.get("step", 0),
                                          "episode": self.episode})
        if self.logger:
            self.logger.log_step(obs, (move, shoot, 0), {
                "frame": frame or 0, "step": msg.get("step", 0), "episode": self.episode,
                "room_idx": msg.get("room", {}).get("idx", 0), "human": human,
                "control": control and not taking, "takeover": taking,
                "timeout": bool(msg.get("timeout")), "wall": self._wall,
            })
        self.prev_action = (move, shoot)

        if not control:
            return None
        if self.delay_ms:
            time.sleep(self.delay_ms / 1000)   # simulate a slow policy
        act = {"v": S.SCHEMA_VERSION, "t": "act", "frame": frame,
               "move": move, "shoot": shoot, "use_active": 0}
        if not taking and (press := self.controller.presses()):
            act["press"] = list(press)
        if self.takeover:
            act["takeover_armed"] = True   # the mod lets a key press through at once
        if taking:
            act["takeover"] = True   # the human has control; marks a correction in raw.jsonl.gz
        dbg = self.controller.debug()
        if dbg:
            act["dbg"] = dbg      # ignored by the mod; kept in raw.jsonl.gz
        return act


# --------------------------------------------------------------------------- serving

def parse_user_line(bridge: Bridge, line: str) -> bool:
    """Handle one line typed by the user. Returns False to quit."""
    line = line.strip()
    if not line:
        bridge.quiet = not bridge.quiet
        print("status line paused: type away, Enter on an empty line brings it back"
              if bridge.quiet else "status line on")
        return True
    head, _, rest = line.partition(" ")
    if head == "quit":
        return False
    if head == "mode":
        if rest in ("record", "control"):
            bridge.mode = rest
            bridge.queue_cmd("mode", mode=rest)
        elif not rest:
            bridge.toggle_mode()
            print(f"mode -> {bridge.mode}")
        else:
            print("usage: mode [record|control]")
    elif head == "takeover":
        if rest in ("on", "off", ""):
            bridge.set_takeover(rest == "on" if rest else not bridge.takeover)
            print(f"takeover {'on: your keys override the agent' if bridge.takeover else 'off'}")
        else:
            print("usage: takeover [on|off]")
    elif bridge.controller.user_command(line):
        pass
    else:
        bridge.queue_cmd("exec", command=line)
        print(f"sent to the game: {line}")
    return True


def run_session(conn: LineConn, bridge: Bridge, user_lines: queue.Queue) -> bool:
    """Serve one connected mod until it disconnects. Returns False if the user quit."""
    last_msg = last_report = time.monotonic()
    stalled = False
    while not conn.closed:
        if not _drain_user(bridge, user_lines):
            return False
        msg = conn.recv()
        now = time.monotonic()
        if msg is None:
            if not conn.closed and now - last_msg > STALL_SECONDS and not stalled:
                print(f"STALLED: no message for {now - last_msg:.1f} s (paused, menu, or frozen)")
                stalled = True
            if stalled and not conn.closed:
                bridge.on_stall(now - last_msg)
            if bridge.pending and not conn.closed:   # commands typed while in a menu
                for reply in bridge.take_pending():
                    conn.send(reply)
            continue
        if stalled:
            print(f"resumed after {now - last_msg:.1f} s")
            stalled = False
        last_msg = now
        try:
            replies, notes = bridge.handle(msg)
        except ProtocolError as e:
            print(f"ERROR: {e}")
            return True
        for n in notes:
            print(n)
        for reply in replies:
            conn.send(reply)
        if now - last_report >= 1.0:
            line = bridge.stats.report(now)
            status = bridge.controller.status()
            if status:
                line += " | " + status
            bridge.show_status()
            if bridge.takeover:
                line += f" | takeover steps {bridge.takeover_steps}"
            if bridge.logger:
                line += f" | logged {bridge.logger.steps}"
            if not bridge.quiet:
                print(line)
            bridge.stats = Stats()
            last_report = now
    return True


def _drain_user(bridge: Bridge, user_lines: queue.Queue) -> bool:
    while True:
        try:
            line = user_lines.get_nowait()
        except queue.Empty:
            return True
        if not parse_user_line(bridge, line):
            return False


def _read_stdin(q: queue.Queue) -> None:
    for line in sys.stdin:
        q.put(line)
    q.put("quit")


def serve(args: argparse.Namespace, controller: Controller | None = None,
          guard_seeds: dict[str, str] | None = None) -> None:
    """Listen for the mod and serve sessions until the user quits.

    `args` needs: port, mode, out, no_log, delay_ms (and pattern if no controller);
    optional `takeover` arms takeover from the start.
    `session_label`: who plays what, for the session folder's name (tools/names.py).
    `guard_seeds`: eval seeds to warn about (human demo recording).
    """
    logger = None if args.no_log else DemoLogger(
        args.out, session=with_label(time.strftime("%Y%m%d-%H%M%S") + S.port_tag(args.port),
                                     getattr(args, "session_label", "")))
    if logger:
        print(f"logging to {logger.dir}")
    takeover = bool(getattr(args, "takeover", False))
    bridge = Bridge(mode=args.mode, controller=controller or PatternController(args.pattern),
                    logger=logger, delay_ms=args.delay_ms, guard_seeds=guard_seeds,
                    takeover=takeover)
    if takeover:
        print("takeover on: press any move/shoot key to take over from the agent; "
              f"it takes back {TAKEOVER_HOLD} steps after you let go")

    user_lines: queue.Queue[str] = queue.Queue()
    threading.Thread(target=_read_stdin, args=(user_lines,), daemon=True).start()

    listener = socket.create_server(("127.0.0.1", args.port))
    listener.settimeout(0.5)
    print(f"listening on 127.0.0.1:{args.port} (mode={args.mode}). Start a run in the game.")
    print("To type a command, press Enter first: it pauses the status line.")
    running = True
    try:
        while running:
            try:
                sock, addr = listener.accept()
            except TimeoutError:
                running = _drain_user(bridge, user_lines)
                continue
            print(f"mod connected from {addr}")
            conn = LineConn(sock)
            running = run_session(conn, bridge, user_lines)
            conn.close()
            if logger:
                logger.flush()
            print("mod disconnected")
    except KeyboardInterrupt:
        pass
    finally:
        listener.close()
        if logger:
            logger.close()
            print(f"saved {logger.steps} steps to {logger.dir}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Isaac Agent bridge server")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--game", dest="port", type=game_port, default=argparse.SUPPRESS,
                   metavar=CHOICES, help="which open copy of the game (docs/several-games.md)")
    p.add_argument("--mode", choices=("record", "control"), default="record")
    p.add_argument("--pattern", choices=PATTERNS, default="square")
    p.add_argument("--out", default="data/demos", help="session root directory")
    p.add_argument("--no-log", action="store_true", help="don't write a session")
    p.add_argument("--delay-ms", type=float, default=0.0,
                   help="sleep before each action, to test the mod's timeout")
    serve(p.parse_args(argv), guard_seeds=eval_seeds())


if __name__ == "__main__":
    main()
