"""Demo and episode logging (SPEC §6).

A session directory holds:
- `raw.jsonl.gz`: every message in both directions, with wall-clock time.
- `decisions.jsonl`: the agent's strategic decisions, if it made any (agent/strategy/options.py;
  read them with tools/decisions.py).
- `chunk_00000.npz`, ...: stacked encoded observations (schema layout), the
  action taken at each step, and per-step metadata. One chunk per
  CHUNK_STEPS steps, written as it fills, so a crash loses little.

Chunks are compressed and written on a background thread: writing one takes
about 200 ms, and blocking the bridge that long stalls the game (M1 recording:
a hitch every 1000 steps).
"""

from __future__ import annotations

import gzip
import json
import threading
import time
from pathlib import Path

import numpy as np

from bridge import schema as S

CHUNK_STEPS = 1000

META_SPEC: dict[str, str] = {
    "frame": "int32",      # game frame (resets each run)
    "step": "int32",       # mod decision-step counter
    "episode": "int32",    # increments on each new run (game_started, not continued)
    "room_idx": "int32",
    "human": "int16",      # raw human input bitmask
    "control": "bool",     # True if the agent acted, False if the human did
    "takeover": "bool",    # the human overrode the agent in control mode (a correction)
    "timeout": "bool",
    "wall": "float64",     # wall-clock time the observation arrived
}


class DemoLogger:
    def __init__(self, root: Path | str = "data/demos", session: str | None = None,
                 chunk_steps: int = CHUNK_STEPS, write_raw: bool = True):
        session = session or time.strftime("%Y%m%d-%H%M%S")
        self.dir = Path(root) / session
        self.dir.mkdir(parents=True, exist_ok=True)
        self.chunk_steps = chunk_steps
        # write_raw=False: chunks only (tools/reencode.py copies the original raw log).
        self._raw = (gzip.open(self.dir / "raw.jsonl.gz", "at", encoding="utf-8")
                     if write_raw else None)
        self._decisions = None         # opened at the first one
        self._chunk = 0
        self._buf: list[tuple[dict, tuple[int, int, int], dict]] = []
        self._writer: threading.Thread | None = None
        self.steps = 0

    def log_msg(self, direction: str, msg: dict, wall: float | None = None) -> None:
        if self._raw is None:
            return
        wall = time.time() if wall is None else wall
        self._raw.write(json.dumps({"dir": direction, "wall": wall, "msg": msg},
                                   separators=(",", ":")) + "\n")

    def log_decision(self, line: dict) -> None:
        if self._decisions is None:
            self._decisions = open(self.dir / "decisions.jsonl", "a", encoding="utf-8")
        self._decisions.write(json.dumps(line, separators=(",", ":")) + "\n")

    def log_step(self, obs: dict[str, np.ndarray], action: tuple[int, int, int],
                 meta: dict) -> None:
        self._buf.append((obs, action, meta))
        self.steps += 1
        if len(self._buf) >= self.chunk_steps:
            self.flush()

    def flush(self, wait: bool = False) -> None:
        """Write buffered steps as the next chunk, in the background unless `wait`."""
        if self._raw is not None:
            self._raw.flush()
        if self._decisions is not None:
            self._decisions.flush()
        if self._buf:
            buf, self._buf = self._buf, []
            path = self.dir / f"chunk_{self._chunk:05d}.npz"
            self._chunk += 1
            self._join()   # one writer at a time keeps chunks in order
            self._writer = threading.Thread(target=_write_chunk, args=(path, buf), daemon=False)
            self._writer.start()
        if wait:
            self._join()

    def _join(self) -> None:
        if self._writer is not None:
            self._writer.join()
            self._writer = None

    def close(self) -> None:
        self.flush(wait=True)
        if self._raw is not None:
            self._raw.close()
        if self._decisions is not None:
            self._decisions.close()


def _write_chunk(path: Path, buf: list) -> None:
    arrays: dict[str, np.ndarray] = {}
    for key, (_, dtype) in S.OBS_SPEC.items():
        arrays[f"obs/{key}"] = np.stack([o[key] for o, _, _ in buf]).astype(dtype)
    for i, (key, (_, dtype)) in enumerate(S.ACTION_SPEC.items()):
        arrays[f"act/{key}"] = np.array([a[i] for _, a, _ in buf], dtype)
    for key, dtype in META_SPEC.items():
        arrays[f"meta/{key}"] = np.array([m.get(key, 0) for _, _, m in buf], dtype)
    arrays["schema_version"] = np.array(S.SCHEMA_VERSION, np.int32)
    tmp = path.with_name(path.name + ".tmp")   # not matched by chunk_*.npz
    with open(tmp, "wb") as f:
        np.savez_compressed(f, **arrays)
    tmp.replace(path)   # readers never see a half-written chunk


def load_session(path: Path | str) -> dict[str, np.ndarray]:
    """Concatenate all chunks of a session into one dict of arrays."""
    chunks = sorted(Path(path).glob("chunk_*.npz"))
    if not chunks:
        raise FileNotFoundError(f"no chunks in {path}")
    parts = [dict(np.load(c)) for c in chunks]
    out = {k: np.concatenate([p[k] for p in parts]) for k in parts[0] if k != "schema_version"}
    out["schema_version"] = parts[0]["schema_version"]
    return out


def read_raw(path: Path | str):
    """Yield raw log records, tolerating a truncated tail (session still open or crashed)."""
    try:
        with gzip.open(Path(path) / "raw.jsonl.gz", "rt", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        return
    except EOFError:
        return
