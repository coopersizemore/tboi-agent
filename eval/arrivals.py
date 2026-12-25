"""How he is when he first gets to a floor: health, resources, items (task V4).

    python -m eval.arrivals eval/results/<ts>... [--stage 4] [--json starts.json]

For full-run evals. `--json` writes one entry per run that got there, with everything a run
started there would need. The mod doesn't say which items he holds, so they are read off the
pedestals that emptied as he lifted something; they join the list when his item count goes up,
at the end of that animation. Items that came another way are counted under `unknown`. The
active item, trinkets, card and pill are in the observation.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from eval.run_eval import same_seed
from eval.run_report import _low_priority, _run_lines
from eval.triage import find_session, read_results
from tools.names import folder

PICKUP_COLLECTIBLE = 100
CATALOG = Path(__file__).parent / "catalog" / "catalog.json"
STATS = ("hearts", "max_hearts", "soul", "eternal", "bone", "coins", "bombs", "keys", "active",
         "active_charge", "trinket0", "trinket1", "card", "pill", "damage", "speed",
         "max_fire_delay", "range", "shot_speed", "luck", "can_fly")
_STAGE = re.compile(r'"stage": ?(\d+)')
_ITEMS = re.compile(r'"n_items": ?(\d+)')
_ACTIVE = re.compile(r'"active": ?(\d+)')
_HOLDING = re.compile(r'"holding": ?true')
SHOW = (("health", "health, half hearts"), ("max_hearts", "red heart containers, halves"),
        ("coins", "coins"), ("bombs", "bombs"), ("keys", "keys"),
        ("n_items", "items held, the active included"))


def _pedestals(obs: dict) -> dict[tuple, int]:
    return {(round(p["x"]), round(p["y"])): int(p["sub"]) for p in obs.get("pickups", [])
            if p.get("var") == PICKUP_COLLECTIBLE and p.get("sub")}


def _lifted(before: dict, now: dict) -> int | None:
    """The item whose pedestal went empty, or got his old active, between two observations of
    a room: the one nearest to him if there are several."""
    if before["room"].get("list_idx") != now["room"].get("list_idx"):
        return None
    p, left = before["player"], _pedestals(now)
    gone = [(math.dist(at, (p["x"], p["y"])), i) for at, i in _pedestals(before).items()
            if left.get(at, 0) in (0, p.get("active", 0))]
    return min(gone)[1] if gone else None


def arrival(lines: Iterable[str], stage: int) -> dict | None:
    """His state at the first observation on `stage`, from one run's log lines."""
    n = None                            # items without the active: a swap dips the full count
    holding = False
    items: list[int] = []
    lifted: int | None = None           # up in the air, not counted yet
    unknown = 0
    last = ""                           # the observation before this one
    for line in lines:
        if '"player"' not in line or not (m := _STAGE.search(line)):
            continue
        k = _ITEMS.search(line)
        active = int(a[1]) if (a := _ACTIVE.search(line)) else 0
        k = int(k[1]) - (active > 0) if k else n
        up = bool(_HOLDING.search(line))
        there = int(m[1]) >= stage
        try:
            if up and not holding and last:
                lifted = _lifted(json.loads(last)["msg"], json.loads(line)["msg"])
            now = json.loads(line)["msg"] if there else None
        except (json.JSONDecodeError, KeyError):
            break                                    # cut off
        if lifted == active:
            lifted = None
        if n is not None and k > n:
            items += [lifted] if lifted else []
            unknown += k - n - bool(lifted)
            lifted = None
        if now:
            p, room = now["player"], now["room"]
            return {"stage": int(room["stage"]), "stage_type": int(room.get("stage_type", 0)),
                    "health": float(p["hearts"] + p.get("soul", 0) + p.get("eternal", 0)),
                    **{s: p.get(s, 0) for s in STATS}, "n_items": p.get("n_items", 0),
                    "items": items, "unknown": unknown}
        n, holding, last = k, up, line
    return None


def load(dirs: list[Path], stage: int) -> tuple[list[dict], int]:
    """(arrivals, runs played)"""
    out, played = [], 0
    for d in dirs:
        rows = read_results(d)
        if any("challenge" in r for r in rows):
            raise SystemExit(f"{d} is a room-suite eval: only full runs reach floors")
        session = find_session(d, d.resolve().parents[2] / "data" / "eval")
        if session is None:
            raise SystemExit(f"couldn't find the session of {d}")
        played += len(rows)
        left = [r for r in rows if int(r["stage_reached"]) >= stage]
        for batch in _run_lines(session):
            if not left:
                break
            seed = str(json.loads(batch[0])["msg"].get("seed", ""))
            row = next((r for r in left if same_seed(seed, str(r["seed"]))), None)
            if row and (a := arrival(batch, stage)):
                left.remove(row)
                out.append({"seed": seed, "results": d.name, **a,
                            "stage_reached": int(row["stage_reached"])})
    return out, played


def names() -> dict[int, str]:
    try:
        items = json.loads(CATALOG.read_text(encoding="utf-8"))["items"]
    except (OSError, KeyError, ValueError):
        return {}
    return {int(i["id"]): str(i.get("name", "")).strip("#").removesuffix("_NAME")
            for i in (items.values() if isinstance(items, dict) else items)}


def table(starts: list[dict], played: int, stage: int) -> list[str]:
    out = [f"{len(starts)} of {played} runs got to stage {stage}.", ""]
    if not starts:
        return out
    out += ["| On arrival | p10 | p25 | p50 | p75 | p90 | mean |", "|---|---|---|---|---|---|---|"]
    for key, text in SHOW:
        v = np.array([s[key] for s in starts], float)
        out.append(f"| {text} | " + " | ".join(
            f"{x:g}" for x in np.percentile(v, (10, 25, 50, 75, 90))) + f" | {v.mean():.1f} |")
    known = names()
    for what, ids in (("Items", [i for s in starts for i in set(s["items"])]),
                      ("Actives", [s["active"] for s in starts if s["active"]])):
        out += ["", f"{what}, by runs that had them: " + ", ".join(
            f"{known.get(i) or i} {n}" for i, n in Counter(ids).most_common(12))]
    out += ["", f"Items not identified: {sum(s['unknown'] for s in starts)} of "
                f"{sum(s['unknown'] + len(s['items']) for s in starts)}."]
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="His state on first reaching a floor")
    ap.add_argument("results", nargs="+", type=folder,
                    help="floor or endless eval/results/<ts> dirs")
    ap.add_argument("--stage", type=int, default=4)
    ap.add_argument("--json", type=Path, help="also write every arrival to this file")
    args = ap.parse_args(argv)
    _low_priority()
    starts, played = load(args.results, args.stage)
    print("\n".join(table(starts, played, args.stage)))
    if args.json:
        args.json.write_text(json.dumps(starts, indent=1), encoding="utf-8")
        print(f"\n{len(starts)} arrivals -> {args.json}")


if __name__ == "__main__":
    main()
