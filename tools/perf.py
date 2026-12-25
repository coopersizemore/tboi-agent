"""Game speed over a session, per minute, from the raw log.

    python -m tools.perf data/demos/<session> [data/eval/<session> ...] [--bucket 60]

fps is game updates per wall second (Game():GetFrameCount(), 30 at full speed),
taken between consecutive obs so restarts and pauses don't count. From mod 0.3.1
on, the mod also reports the longest render frame per obs (`render_max_ms`; 16.7
at 60 Hz), the render frames over 25 ms, and the time spent in our own Lua
callbacks (`lua_ms`, lockstep wait excluded). If fps drops while `lua_ms` stays
flat, the time goes to the game itself (rendering, the GPU, the machine), not the mod.
"""

from __future__ import annotations

import argparse
import statistics
from pathlib import Path

from bridge.logger import read_raw
from tools.names import folder


def obs_rows(session: Path) -> list[dict]:
    rows = []
    for rec in read_raw(session):
        m = rec["msg"]
        if m.get("t") == "obs":
            rows.append({"wall": rec["wall"], "frame": int(m.get("frame", 0)),
                         "render_max_ms": m.get("render_max_ms"), "slow": m.get("slow_frames"),
                         "lua_ms": m.get("lua_ms"), "mode": m.get("mode")})
    return rows


def table(rows: list[dict], bucket_s: float = 60.0) -> list[dict]:
    if not rows:
        return []
    t0 = rows[0]["wall"]
    out: dict[int, dict] = {}
    for a, b in zip(rows, rows[1:], strict=False):
        k = int((a["wall"] - t0) // bucket_s)
        o = out.setdefault(k, {"t": k, "frames": 0, "wall": 0.0, "render": [], "lua": [],
                               "slow": 0, "obs": 0, "mode": a["mode"]})
        o["obs"] += 1
        df, dw = b["frame"] - a["frame"], b["wall"] - a["wall"]
        if 0 < df <= 10 and dw < 1.0:    # skip restarts, pauses and menus
            o["frames"] += df
            o["wall"] += dw
        if a["render_max_ms"] is not None:
            o["render"].append(float(a["render_max_ms"]))
            o["lua"].append(float(a["lua_ms"] or 0))
            o["slow"] += int(a["slow"] or 0)
    res = []
    for k in sorted(out):
        o = out[k]
        res.append({
            "t": k, "obs": o["obs"], "mode": o["mode"],
            "fps": o["frames"] / o["wall"] if o["wall"] else None,
            "render_max_ms": statistics.mean(o["render"]) if o["render"] else None,
            "slow_per_obs": o["slow"] / len(o["render"]) if o["render"] else None,
            "lua_ms": statistics.mean(o["lua"]) if o["lua"] else None,
        })
    return res


def _f(v, fmt: str) -> str:
    return "-" if v is None else format(v, fmt)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Game speed per minute from session raw logs")
    p.add_argument("sessions", nargs="+", type=folder)
    p.add_argument("--bucket", type=float, default=60.0, help="seconds per row")
    a = p.parse_args(argv)
    for s in a.sessions:
        rows = table(obs_rows(s), a.bucket)
        fps = [r["fps"] for r in rows if r["fps"]]
        mean = statistics.mean(fps) if fps else None
        low = min(fps) if fps else None
        print(f"== {s}  ({len(rows)} rows, fps mean {_f(mean, '.1f')}, min {_f(low, '.1f')})")
        print("  min   obs   fps  render_max  slow/obs  lua_ms  mode")
        for r in rows:
            print(f"  {r['t']:3d} {r['obs']:5d} {_f(r['fps'], '5.1f')}"
                  f" {_f(r['render_max_ms'], '10.1f')} {_f(r['slow_per_obs'], '9.2f')}"
                  f" {_f(r['lua_ms'], '7.2f')}  {r['mode']}")


if __name__ == "__main__":
    main()
