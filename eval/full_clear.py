"""What exploring a floor to the end costs him (docs/TASKS.md S19).

    python -m eval.full_clear eval/results/<ts>... data/agent/<ts>...

Once he has seen the boss room, the treasure room and the shop (their doors are enough; from
stage 7 on only the boss room exists), nothing forces him into another room. What happens in
rooms he enters for the first time after that is the price of the full clear, and what he gains
there is what he gets for it. Not counted as such: those three rooms, the deal room, and the
room he was in when he saw the last of them.

Takes results of full-run evals, and folders of played sessions (`agent.run`). Damage is in
half hearts. Items are counted where they were picked up.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from agent.world import ROOM_ANGEL, ROOM_DEVIL
from eval import run_report as RR
from tools.names import folder

NOT_EXTRA = RR.GOALS | {ROOM_DEVIL, ROOM_ANGEL}


@dataclass
class Floor:
    """One floor on which he knew all three rooms before leaving or dying."""
    stage: int
    hp: float                                        # when he knew them
    hp_boss: float | None = None                     # on first entering the boss room after it
    extra: Counter = field(default_factory=Counter)  # rooms, lost, spent, gained, items
    back: Counter = field(default_factory=Counter)   # the same on ground he already knew
    died: str = ""                                   # "extra", "back" or "goal"


def floors(run: RR.RunLog, died: bool) -> list[Floor]:
    lost = Counter()
    for h in run.hits:
        lost[h.visit] += h.amount
    out: list[Floor] = []
    seen, floor = set(), None
    for i, v in enumerate(run.visits):
        new = (v.stage, v.room) not in seen
        seen.add((v.stage, v.room))
        if floor is not None and floor.stage != v.stage:
            floor = None
        if floor is None:
            if v.found:
                floor = Floor(v.stage, v.hp_out)
                out.append(floor)
            continue
        if v.type == RR.ROOM_BOSS and floor.hp_boss is None:
            floor.hp_boss = v.hp_in
        where = "goal" if v.type in NOT_EXTRA else "extra" if new else "back"
        if where != "goal":
            getattr(floor, where).update(rooms=1, lost=lost[i], spent=v.spent, gained=v.gained,
                                         items=v.items)
        if died and i == len(run.visits) - 1:
            floor.died = where
    return out


def _died(run: RR.RunLog) -> bool:
    """A played session has no outcome: he died if the last hit took all he had."""
    if run.outcome:
        return run.outcome == "death"
    v = run.visits[-1]
    last = [h.amount for h in run.hits if h.visit == len(run.visits) - 1]
    return v.hp_out <= 0 or bool(last) and v.hp_out <= last[-1]


def table(runs: list[RR.RunLog]) -> list[str]:
    all_ = [f for r in runs for f in floors(r, _died(r))]
    if not all_:
        return ["He never knew all three rooms of a floor before leaving it.", ""]
    total = len({(i, v.stage) for i, r in enumerate(runs) for v in r.visits})
    rows = []
    groups = [("1-2", 1, 2), ("3-4", 3, 4), ("5-6", 5, 6), ("7+", 7, 99), ("all", 1, 99)]
    for name, lo, hi in groups:
        fs = [f for f in all_ if lo <= f.stage <= hi]
        if not fs:
            continue
        extra = sum((f.extra for f in fs), Counter())
        back = sum((f.back for f in fs), Counter())
        n, k = extra["rooms"], len(fs)
        per = [f"{extra[x] / n:.2f}" if n else "-" for x in ("lost", "spent", "gained", "items")]
        rows.append([name, k, f"{n / k:.1f}", *per,
                     f"{(extra['gained'] - extra['lost'] - extra['spent']) / k:+.1f}",
                     f"{(back['gained'] - back['lost'] - back['spent']) / k:+.1f}",
                     sum(f.died == "extra" for f in fs)])
    met = [f for f in all_ if f.hp_boss is not None]
    lines = [f"{len(all_)} of {total} floors.", "", *RR._table(
        ["stages", "floors", "extra rooms per floor", "lost per extra room", "spent on purpose",
         "gained", "items", "net health per floor, extra rooms", "net, walking back",
         "died in an extra room"], rows)]
    if met:
        lines += [f"Health when he knew all three: {sum(f.hp for f in met) / len(met):.1f}; on "
                  f"entering the boss room after that: "
                  f"{sum(f.hp_boss for f in met) / len(met):.1f} ({len(met)} floors).", ""]
    return lines


def section(a: list[RR.RunLog], b: list[RR.RunLog] | None = None) -> list[str]:
    head = ["## What full clears cost", "", "From the moment he knew the boss room, the treasure "
            "room and the shop (stage 7 on: the boss room): rooms he still went into for the "
            "first time. In half hearts.", ""]
    if b is None:
        return head + table(a)
    return [*head, "Before:", "", *table(a), "After:", "", *table(b)]


def load(path: Path) -> list[RR.RunLog]:
    if (path / "results.jsonl").exists():
        return RR.load_group([path]).runs
    return RR.walk_session(path)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="What exploring a floor to the end costs him")
    ap.add_argument("sources", nargs="+", type=folder,
                    help="eval/results/<ts> dirs of full runs, or data/agent/<ts> sessions")
    args = ap.parse_args(argv)
    print("\n".join(section([r for p in args.sources for r in load(p)])))


if __name__ == "__main__":
    main()
