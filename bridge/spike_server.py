"""M0 spike server: TCP/JSONL bridge for spikes 1-4 and 6 (SPEC §16).

Run on Windows, then start the game with --luadebug and the project mod enabled:

    python -m bridge.spike_server --mode record
    python -m bridge.spike_server --mode control --pattern square

Type into this terminal while it runs:
    mode record | mode control      switch the mod's mode
    pattern still|square|spin|random
    <anything else>                 run it as a debug-console command in the game,
                                    e.g. `giveitem c118`, `goto s.boss.1010`, `seed GGGG GGGG`
    quit

Every message is logged to data/spikes/<timestamp>.jsonl. Once a second it prints
update rate, decision-step rate and lockstep latency. "STALLED" lines mean no
observation for over 2 s (paused, unfocused or frozen game).

Uses only the standard library, so it runs before any environment is set up.
"""

from __future__ import annotations

import argparse
import json
import queue
import random
import socket
import statistics
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from bridge.schema import DEFAULT_PORT, MOVE, SCHEMA_VERSION, SHOOT, input_bits_to_action

PATTERNS = ("still", "square", "spin", "random")
STALL_SECONDS = 2.0


# --------------------------------------------------------------------------- wire

class LineConn:
    """Newline-delimited JSON over a socket, with a receive timeout."""

    def __init__(self, sock: socket.socket, timeout: float = 0.25):
        self.sock = sock
        self.sock.settimeout(timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._buf = b""
        self.closed = False

    def send(self, msg: dict) -> None:
        self.sock.sendall(json.dumps(msg, separators=(",", ":")).encode() + b"\n")

    def recv(self) -> dict | None:
        """Return the next message, or None if nothing arrived before the timeout."""
        while b"\n" not in self._buf:
            try:
                chunk = self.sock.recv(65536)
            except TimeoutError:
                return None
            except OSError:
                self.closed = True
                return None
            if not chunk:
                self.closed = True
                return None
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        line = line.strip()
        if not line:
            return self.recv()
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            # The game's json.lua writes numbers with tostring(), so NaN/inf
            # come out as invalid JSON. Report instead of crashing.
            return {"t": "bad_json", "raw": line[:200].decode(errors="replace")}

    def close(self) -> None:
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass


# --------------------------------------------------------------------------- logic

@dataclass
class Stats:
    t0: float = field(default_factory=time.monotonic)
    first_frame: int | None = None
    last_frame: int | None = None
    steps: int = 0
    timeouts: int = 0
    think_ms: list[float] = field(default_factory=list)
    wait_ms: list[float] = field(default_factory=list)
    human: dict[str, int] = field(default_factory=dict)

    def report(self, now: float) -> str:
        dt = max(now - self.t0, 1e-6)
        ups = 0.0
        if self.first_frame is not None and self.last_frame is not None:
            ups = (self.last_frame - self.first_frame) / dt
        parts = [f"updates/s {ups:5.1f}", f"steps/s {self.steps / dt:5.1f}"]
        if self.wait_ms:
            parts.append(f"mod wait ms mean {statistics.fmean(self.wait_ms):5.2f} "
                         f"p95 {_p95(self.wait_ms):5.2f} max {max(self.wait_ms):5.2f}")
        if self.think_ms:
            parts.append(f"py think ms p95 {_p95(self.think_ms):4.2f}")
        if self.timeouts:
            parts.append(f"TIMEOUTS {self.timeouts}")
        if self.human:
            parts.append("human " + " ".join(f"{k}:{v}" for k, v in sorted(self.human.items())))
        return " | ".join(parts)


def _p95(xs: list[float]) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(0.95 * len(s)))]


class SpikeLogic:
    """Protocol handling without sockets, so tests can drive it directly."""

    def __init__(self, mode: str = "record", pattern: str = "square", seed: int = 0,
                 delay_ms: float = 0.0):
        self.mode = mode
        self.delay_ms = delay_ms
        self.pattern = pattern
        self.rng = random.Random(seed)
        self.pending: list[dict] = []
        self.hello: dict | None = None
        self.stats = Stats()
        self._random_act = (0, 0)

    # Commands typed by the user, sent before the next action.
    def queue_cmd(self, name: str, **args) -> None:
        self.pending.append({"v": SCHEMA_VERSION, "t": "cmd", "name": name, "args": args})

    def on_connect(self) -> list[dict]:
        self.hello = None
        self.stats = Stats()
        return []

    def handle(self, msg: dict) -> tuple[list[dict], list[str]]:
        """Process one message from the mod. Returns (replies, lines to print)."""
        t = msg.get("t")
        out: list[dict] = []
        notes: list[str] = []

        if t == "hello":
            self.hello = msg
            notes.append("hello: " + json.dumps(msg))
            if msg.get("v") != SCHEMA_VERSION:
                raise ProtocolError(f"schema mismatch: mod v={msg.get('v')} "
                                    f"bridge v={SCHEMA_VERSION}")
            # Tell the mod which mode we want.
            self.queue_cmd("mode", mode=self.mode)
            out.extend(self._flush())
            return out, notes

        if t == "event":
            notes.append(f"event {msg.get('name')}: " + json.dumps(msg))
            return out, notes

        if t != "obs":
            notes.append(f"unknown message type {t!r}")
            return out, notes

        t_recv = time.perf_counter()
        st = self.stats
        frame = msg.get("frame")
        if isinstance(frame, int):
            if st.first_frame is None:
                st.first_frame = frame
            st.last_frame = frame
        st.steps += 1
        if msg.get("timeout"):
            st.timeouts += 1
        if isinstance(msg.get("wait_ms"), (int, float)) and msg.get("mode") == "control":
            st.wait_ms.append(float(msg["wait_ms"]))

        bits = msg.get("human_ci")
        if isinstance(bits, int) and bits:
            move, shoot = input_bits_to_action(bits)
            key = f"{MOVE[move]}/{SHOOT[shoot]}"
            st.human[key] = st.human.get(key, 0) + 1

        out.extend(self._flush())
        if msg.get("mode") == "control":
            move, shoot = self.action(msg.get("step", st.steps))
            if self.delay_ms:
                time.sleep(self.delay_ms / 1000)  # simulate a slow policy (spike 3)
            out.append({"v": SCHEMA_VERSION, "t": "act", "frame": frame,
                        "move": move, "shoot": shoot, "use_active": 0})
            st.think_ms.append((time.perf_counter() - t_recv) * 1000)
        return out, notes

    def action(self, step: int) -> tuple[int, int]:
        if self.pattern == "still":
            return 0, 0
        if self.pattern == "square":
            # Walk N, E, S, W for 15 steps each (1 s at 30 updates/s and interval 2)
            # while turning the shot direction every 10 steps.
            move = (MOVE.index("N"), MOVE.index("E"), MOVE.index("S"), MOVE.index("W"))
            return move[(step // 15) % 4], 1 + (step // 10) % 4
        if self.pattern == "spin":
            return 0, 1 + step % 4
        if self.pattern == "random":
            if step % 5 == 0:
                self._random_act = (self.rng.randrange(len(MOVE)), self.rng.randrange(len(SHOOT)))
            return self._random_act
        raise ValueError(self.pattern)

    def _flush(self) -> list[dict]:
        out, self.pending = self.pending, []
        return out


class ProtocolError(Exception):
    pass


# --------------------------------------------------------------------------- server

def parse_user_line(logic: SpikeLogic, line: str) -> bool:
    """Handle one line typed by the user. Returns False to quit."""
    line = line.strip()
    if not line:
        return True
    head, _, rest = line.partition(" ")
    if head == "quit":
        return False
    if head == "mode":
        if rest in ("record", "control"):
            logic.mode = rest
            logic.queue_cmd("mode", mode=rest)
        else:
            print("usage: mode record|control")
    elif head == "pattern":
        if rest in PATTERNS:
            logic.pattern = rest
            print(f"pattern -> {rest}")
        else:
            print(f"usage: pattern {'|'.join(PATTERNS)}")
    else:
        logic.queue_cmd("exec", command=line)
    return True


def serve(args: argparse.Namespace) -> None:
    logic = SpikeLogic(mode=args.mode, pattern=args.pattern, delay_ms=args.delay_ms)
    log_path = Path(args.log) if args.log else (
        Path("data/spikes") / time.strftime("%Y%m%d-%H%M%S.jsonl"))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("a", encoding="utf-8")
    print(f"logging to {log_path}")

    user_lines: queue.Queue[str] = queue.Queue()
    threading.Thread(target=_read_stdin, args=(user_lines,), daemon=True).start()

    listener = socket.create_server(("127.0.0.1", args.port))
    listener.settimeout(0.5)
    print(f"listening on 127.0.0.1:{args.port} (mode={args.mode}, pattern={args.pattern})")

    running = True
    try:
        while running:
            try:
                sock, addr = listener.accept()
            except TimeoutError:
                running = _drain_user(logic, user_lines)
                continue
            print(f"mod connected from {addr}")
            conn = LineConn(sock)
            logic.on_connect()
            running = _session(conn, logic, log, user_lines)
            conn.close()
            print("mod disconnected")
    except KeyboardInterrupt:
        pass
    finally:
        listener.close()
        log.close()


def _session(conn: LineConn, logic: SpikeLogic, log, user_lines: queue.Queue) -> bool:
    last_msg = last_report = time.monotonic()
    stalled = False
    while not conn.closed:
        if not _drain_user(logic, user_lines):
            return False
        msg = conn.recv()
        now = time.monotonic()
        if msg is None:
            if not conn.closed and now - last_msg > STALL_SECONDS and not stalled:
                print(f"STALLED: no message for {now - last_msg:.1f} s "
                      "(paused, unfocused, menu, or frozen)")
                stalled = True
            # Commands typed while the game is in a menu still go out.
            if logic.pending and not conn.closed:
                for reply in logic._flush():
                    conn.send(reply)
            continue
        if stalled:
            print(f"resumed after {now - last_msg:.1f} s")
            stalled = False
        last_msg = now
        log.write(json.dumps({"dir": "in", "wall": time.time(), "msg": msg}) + "\n")
        try:
            replies, notes = logic.handle(msg)
        except ProtocolError as e:
            print(f"ERROR: {e}")
            return True
        for n in notes:
            print(n)
        for reply in replies:
            conn.send(reply)
            log.write(json.dumps({"dir": "out", "wall": time.time(), "msg": reply}) + "\n")
        if now - last_report >= 1.0:
            print(logic.stats.report(now))
            logic.stats = Stats()
            last_report = now
    return True


def _drain_user(logic: SpikeLogic, user_lines: queue.Queue) -> bool:
    while True:
        try:
            line = user_lines.get_nowait()
        except queue.Empty:
            return True
        if not parse_user_line(logic, line):
            return False


def _read_stdin(q: queue.Queue) -> None:
    for line in sys.stdin:
        q.put(line)
    q.put("quit")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--mode", choices=("record", "control"), default="record")
    p.add_argument("--pattern", choices=PATTERNS, default="square")
    p.add_argument("--delay-ms", type=float, default=0.0,
                   help="sleep before each action, to test the mod's timeout (spike 3)")
    p.add_argument("--log", help="JSONL log path (default data/spikes/<timestamp>.jsonl)")
    serve(p.parse_args(argv))


if __name__ == "__main__":
    main()
