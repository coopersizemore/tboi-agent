"""Replay a recorded session as a self-contained HTML page (SPEC §11.8).

    python -m tools.replay data/demos/<session>            # writes <session>/replay.html
    python -m tools.replay data/demos/<session> --start 2000 --steps 3000

Left: the room as the game reported it (raw positions). Right: the AI's view,
drawn from the *encoded* arrays (tile window and entity slots). If the two
disagree, the encoder is wrong. Space = play/pause, arrows = step, [ ] = speed.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np

from bridge import schema as S
from bridge.encode import parse_grid
from tools.names import folder


def _chunks(session: Path, start: int, steps: int) -> tuple[dict, int]:
    """The encoded steps [start, start + steps) of a session, and how many of them there are.
    Only the chunks they are in are read: a night of play is hundreds."""
    paths = sorted(session.glob("chunk_*.npz"))
    if not paths:
        raise FileNotFoundError(f"no chunks in {session}")
    with np.load(paths[0]) as z:
        version = int(z["schema_version"])
    # A session that only lacks features appended since (v6, v7) reads the same.
    if not S.policy_loadable(version):
        raise SystemExit(f"{session} was recorded with schema v{version}, "
                         f"but this code is v{S.SCHEMA_VERSION}. Record a new session.")
    parts, at = [], 0
    for path in paths:
        with np.load(path) as z:
            size = len(z["meta/frame"])
            lo, hi = max(start - at, 0), min(start + steps - at, size)
            if lo < hi:
                parts.append({k: z[k][lo:hi] for k in z.files if k != "schema_version"})
        at += size
        if at >= start + steps:
            break
    if not parts:
        return {}, 0
    data = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    return data, len(data["meta/frame"])


def _raw(session: Path, start: int, end: int) -> tuple[list[dict], list[tuple[int, dict]], dict]:
    """The raw observations [start, end), the events between them, and the last observation
    before them that has the room's grid. Lines before the window are only skimmed: decoding a
    night of play takes minutes."""
    obs, events, count, last_grid = [], [], 0, None
    try:
        with gzip.open(session / "raw.jsonl.gz", "rb") as f:
            for line in f:
                if b'"t":"obs"' in line:
                    if count >= start:
                        obs.append(json.loads(line)["msg"])
                    elif b'"grid":' in line:
                        last_grid = line
                    count += 1
                    if count >= end:
                        break
                elif count >= start and b'"t":"event"' in line:
                    rec = json.loads(line)
                    if rec["dir"] == "in":
                        events.append((count, rec["msg"]))
    except (EOFError, json.JSONDecodeError):
        pass                      # still being written, or cut off by a crash
    return obs, events, json.loads(last_grid)["msg"] if last_grid else {}


def build(session: Path, start: int, steps: int) -> dict:
    data, n = _chunks(session, start, steps)
    raw_obs, events, before = _raw(session, start, start + n)
    n = min(n, len(raw_obs))

    # Room grids (full room), carried forward like the encoder does.
    grids, grid_ids, current = [], [], -1
    for i in range(-1, n):
        g = parse_grid((raw_obs[i] if i >= 0 else before).get("room", {}))
        if g is not None:
            grids.append({"w": g.w, "h": g.h, "g0": [g.g0_x, g.g0_y],
                          "cells": _dominant(g.classes).tolist()})
            current = len(grids) - 1
        if i >= 0:
            grid_ids.append(current)

    frames = []
    ef = {k: S.ENEMY_FEATURES.index(k)
          for k in ("dx", "dy", "radius", "is_boss", "is_intangible", "attacking")}
    pf = {k: S.PROJECTILE_FEATURES.index(k) for k in ("dx", "dy", "vx", "vy", "radius")}
    hf = {k: S.HAZARD_FEATURES.index(k) for k in S.HAZARD_FEATURES}
    plf = {k: S.PLAYER_FEATURES.index(k)
           for k in ("red", "soul", "black", "iframes", "tile_dx", "tile_dy")}
    for i in range(n):
        m = raw_obs[i]
        p = m["player"]
        em = data["obs/enemies_mask"][i]
        pm = data["obs/projectiles_mask"][i]
        hm = data["obs/hazards_mask"][i]
        frames.append({
            "f": m.get("frame"), "room": m.get("room", {}).get("idx"), "g": grid_ids[i],
            "p": [p["x"], p["y"], p.get("size", 10)],
            "hp": [round(float(data["obs/player"][i, plf[k]]) * S.HEART_SCALE)
                   for k in ("red", "soul", "black")],
            "if": int(p.get("iframes", 0)),
            "off": [_r(data["obs/player"][i, plf["tile_dx"]]),
                    _r(data["obs/player"][i, plf["tile_dy"]])],
            "n": [[o["x"], o["y"], o["size"], int(bool(o.get("active"))), o.get("type", 0)]
                  for o in m.get("npcs", [])],
            "pr": [[o["x"], o["y"], o["size"], o["vx"], o["vy"]] for o in m.get("projectiles", [])],
            "tr": [[o["x"], o["y"]] for o in m.get("tears", [])],
            "la": [[o["x"], o["y"], o.get("ex", o["x"]), o.get("ey", o["y"]), o.get("size", 4)]
                   for o in m.get("lasers", [])],
            "cr": [[o["x"], o["y"], o["size"]] for o in m.get("creep", [])],
            "pk": [[o["x"], o["y"]] for o in m.get("pickups", [])],
            "bo": [[o["x"], o["y"], int(o.get("spawner", 0) == 1)] for o in m.get("bombs", [])],
            "a": [int(data["act/move"][i]), int(data["act/shoot"][i])],
            "ctl": bool(data["meta/control"][i]),
            "win": _dominant(data["obs/tiles"][i]).tolist(),
            "e": [[_r(r[ef["dx"]]), _r(r[ef["dy"]]), _r(r[ef["radius"]]), int(r[ef["is_boss"]]),
                   int(r[ef["is_intangible"]]), int(r[ef["attacking"]])]
                  for r in data["obs/enemies"][i][em]],
            "ep": [[_r(r[pf[k]]) for k in ("dx", "dy", "vx", "vy", "radius")]
                   for r in data["obs/projectiles"][i][pm]],
            "eh": [[_r(r[hf[k]]) if hf[k] < len(r) else 0 for k in S.HAZARD_FEATURES]
                   for r in data["obs/hazards"][i][hm]],
            "ms": [round(float(m.get("build_ms", 0)), 2), round(float(m.get("wait_ms", 0)), 2)],
        })
    ev = [{"i": i - start, "name": m.get("name"),
           "text": ", ".join(f"{k}={v}" for k, v in m.items()
                             if k not in ("t", "v", "name", "frame"))}
          for i, m in events if start <= i < start + n]
    return {"session": session.name, "start": start, "grids": grids, "frames": frames,
            "events": ev, "channels": list(S.TILE_CHANNELS), "move": list(S.MOVE),
            "shoot": list(S.SHOOT), "win": [S.WINDOW_W, S.WINDOW_H], "tile": S.TILE}


def _dominant(onehot: np.ndarray) -> np.ndarray:
    """(…, C) one-hot -> channel index + 1, or 0 for empty floor."""
    return np.where(onehot.max(-1) > 0, onehot.argmax(-1) + 1, 0).astype(np.int8)


def _r(x) -> float:
    return round(float(x), 3)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("session", type=folder)
    ap.add_argument("--start", type=int, default=0, help="first step")
    ap.add_argument("--steps", type=int, default=0,
                    help="max steps (default: all; about 0.8 MB per 1000 steps)")
    ap.add_argument("-o", "--out", type=Path, help="output HTML (default <session>/replay.html)")
    args = ap.parse_args(argv)
    payload = build(args.session, args.start, args.steps or 10**9)
    out = args.out or args.session / "replay.html"
    template = (Path(__file__).parent / "replay_template.html").read_text(encoding="utf-8")
    html = template.replace("/*DATA*/null", json.dumps(payload, separators=(",", ":")))
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out} ({len(payload['frames'])} steps). Open it in a browser.")



if __name__ == "__main__":
    main()
