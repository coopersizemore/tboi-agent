"""How much to play: the smallest difference an eval of a given size can show.

    python -m eval.power eval/results/<ts of one policy> --vs <ts of another> [--line fights]

Give two evals of the same kind that played the same seeds or gauntlets (any two policies do:
only the spread matters). Prints, for a range of sizes, the difference in the main measure
that would come out significant 4 times in 5, and what that costs. Use it to size a new
protocol in eval/protocols.toml instead of picking a number.

`--line`: for full runs, a line of the health budget (budget.LINES) instead of stage reached,
e.g. `fights`, what fighters are judged by. It reads the logs.

Two full-run evals on different seeds work too: the spread is then that of single runs, and
the table holds for two sides that don't share seeds.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from eval import gauntlet
from eval.verdict import stage_rows
from tools.names import folder

FACTOR = 1.96 + 0.84             # two-sided 5%, 80% power
SIZES = (10, 20, 25, 30, 40, 50, 60, 75, 100, 150)


def spread(base: list[Path], cand: list[Path]) -> tuple[float, str]:
    """Standard deviation of one unit's difference, and what a unit is."""
    if _is_gauntlet(base):
        a, b = gauntlet.load(base), gauntlet.load(cand)
        d = [np.mean([p.cleared for p in b[g]]) - np.mean([p.cleared for p in a[g]])
             for g in a if g in b]
        unit = "gauntlets (rooms cleared of 8)"
    else:
        a, b = dict(stage_rows(base)), dict(stage_rows(cand))
        d = [b[s] - a[s] for s in b if s in a]
        unit = "runs on the same seeds (stage reached)"
        if len(d) < 10:
            sd = np.sqrt(np.var(list(a.values()), ddof=1) + np.var(list(b.values()), ddof=1))
            return float(sd), "runs per side on different seeds (stage reached)"
    if len(d) < 10:
        raise SystemExit("fewer than 10 played by both sides: too few to estimate the spread")
    return float(np.std(d, ddof=1)), unit


def line_spread(base: list[Path], cand: list[Path], key: str) -> tuple[float, str, float]:
    """As `spread`, for a line that is a ratio of sums: from the bootstrap of the difference."""
    from eval import budget
    from eval import run_report as RR
    b = budget.compare(RR.load_group(base).runs, RR.load_group(cand).runs)
    r = b.row(key)
    n = b.pairs or 2 / (1 / b.n_base + 1 / b.n_cand)
    how = "runs on the same seeds" if b.pairs else "runs per side on different seeds"
    return (r.hi - r.lo) / 3.92 * n ** 0.5, f"{how} ({key})", r.base


def shown(sd: float, n: int) -> float:
    return FACTOR * sd / n ** 0.5


def _rows(dirs: list[Path]) -> list[dict]:
    return [json.loads(x) for d in dirs for x in
            (d / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def _is_gauntlet(dirs: list[Path]) -> bool:
    return any("gauntlet" in r for r in _rows(dirs))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="The smallest difference an eval size can show")
    ap.add_argument("results", nargs="+", type=folder)
    ap.add_argument("--vs", nargs="+", type=folder, required=True)
    ap.add_argument("--line", help="a line of the health budget: fights, boss, outside, gained...")
    args = ap.parse_args(argv)
    level = None
    if args.line:
        sd, unit, level = line_spread(args.results, args.vs, args.line)
    else:
        sd, unit = spread(args.results, args.vs)
    rows = _rows(args.vs)
    units = len({r["gauntlet"] for r in rows}) if _is_gauntlet(args.vs) else len(rows)
    each = sum(r["wall_s"] for r in rows) / 60 / units
    print(f"spread of one difference: {sd:.2f}\n\n{unit:>48}  shows   costs")
    for n in SIZES:
        print(f"{n:48d}  {shown(sd, n):5.2f}  {n * each / 60:5.1f} h"
              + (f"  ({100 * shown(sd, n) / level:.0f}%)" if level else ""))


if __name__ == "__main__":
    main()
