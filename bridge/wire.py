"""Newline-delimited JSON over TCP (SPEC §6). Standard library only."""

from __future__ import annotations

import json
import socket


class LineConn:
    """One JSONL connection with a receive timeout."""

    def __init__(self, sock: socket.socket, timeout: float = 0.25):
        self.sock = sock
        self.sock.settimeout(timeout)
        if sock.family in (socket.AF_INET, socket.AF_INET6):   # not on Linux socketpairs
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._buf = b""
        self.closed = False

    def send(self, msg: dict) -> None:
        self.sock.sendall(json.dumps(msg, separators=(",", ":")).encode() + b"\n")

    def recv(self) -> dict | None:
        """Return the next message, or None if nothing arrived before the timeout."""
        while b"\n" not in self._buf:
            try:
                chunk = self.sock.recv(1 << 16)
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
            # would come out as invalid JSON. Report instead of crashing.
            return {"t": "bad_json", "raw": line[:200].decode(errors="replace")}

    def close(self) -> None:
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass
