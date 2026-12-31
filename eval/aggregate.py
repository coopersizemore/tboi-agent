"""Pool several eval runs into one report, and compare two groups of runs.

    python -m eval.aggregate 20261217-022403 20261217-104136 20261217-122454
    python -m eval.aggregate <baseline runs...> --vs <candidate runs...>
    python -m eval.aggregate eval/baselines/m2-scripted/* --vs <ts1> <ts2> <ts3>

Arguments are eval/results/<ts> directories or bare timestamps. A single 10-seed
run is too noisy to rank policies (the M2 baseline scored 6/10, 3/10 and 2/10
on the same commit and seeds), so compare groups of runs. `--vs` compares two:
- Room suites: room by room (eval/paired.py). Both groups may span the same several
  suites (rooms-wide + rooms-wide-train: about 180 rooms instead of 59).
- Floor evals: a two-sided Fisher exact test on seed successes, a permutation test on
  hits per room, and a per-seed table.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import statistics
from dataclasses import dataclass
from pathlib import Path

from eval import paired
from eval.counting import succeeded
from eval.run_eval import RESULTS, _p90
from tools.names import find

# Room-eval outcomes that say nothing about the player (no enemies in the room,
# the setup failed, the human retried): left out of success and hit rates.
UNSCORED = ("empty", "setup_failed", "retried")


@dataclass
class Run:
    name: str
    commit: str
    results: list[dict]
    unscored: dict[str, int] | None = None
    suite: str | None = None      # room suite name (eval/suite_id.py); None for floor evals


def load_run(arg: str) -> Run:
    path = find(arg)
    if not path.exists():
        path = find(RESULTS / arg)
    results = [json.loads(line) for line in
               (path / "results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    commit = "unknown"
    summary = path / "summary.md"
    if summary.exists():
        m = re.search(r"commit `([^`]+)`", summary.read_text(encoding="utf-8"))
        if m:
            commit = m.group(1)
    unscored: dict[str, int] = {}
    for r in results:
        if r["outcome"] in UNSCORED:
            unscored[r["outcome"]] = unscored.get(r["outcome"], 0) + 1
    from eval.suite_id import suite_of
    return Run(path.name, commit, [r for r in results if r["outcome"] not in UNSCORED], unscored,
               suite_of(results))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a success rate k/n."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def fisher_p(a: int, n1: int, b: int, n2: int) -> float:
    """Two-sided Fisher exact p-value: a/n1 successes vs. b/n2."""
    k, n = a + b, n1 + n2

    def prob(x: int) -> float:
        return math.comb(n1, x) * math.comb(n2, k - x) / math.comb(n, k)

    p0 = prob(a)
    lo, hi = max(0, k - n2), min(k, n1)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= p0 * (1 + 1e-9)))


def perm_p(xs: list[float], ys: list[float], n_perm: int = 10000, seed: int = 0) -> float:
    """Two-sided permutation p-value for a difference in means."""
    if not xs or not ys:
        return 1.0
    rng = random.Random(seed)
    pool = xs + ys
    obs = abs(statistics.mean(xs) - statistics.mean(ys))
    hits = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        a, b = pool[:len(xs)], pool[len(xs):]
        hits += abs(statistics.mean(a) - statistics.mean(b)) >= obs - 1e-12
    return (hits + 1) / (n_perm + 1)


def _hpr(runs: list[Run]) -> list[float]:
    return [r["hits_per_room"] for run in runs for r in run.results]


def _ok(r: dict) -> bool:
    return succeeded(r)


def _stats(runs: list[Run]) -> dict:
    rs = [r for run in runs for r in run.results]
    n = len(rs)
    k = sum(_ok(r) for r in rs)
    tiers: dict[str, int] = {}
    counts: dict[str, int] = {}
    outcomes: dict[str, int] = {}
    death_stage: dict[int, int] = {}
    for r in rs:
        outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
        if r["outcome"] == "death":
            death_stage[r["stage_reached"]] = death_stage.get(r["stage_reached"], 0) + 1
        for t, v in r["hits"].items():
            tiers[t] = tiers.get(t, 0) + v
        for c, v in r["counts"].items():
            counts[c] = counts.get(c, 0) + v
    per_room = [r["hits_per_room"] for r in rs]
    hits = sum(r["hits_total"] for r in rs)
    rooms = sum(r["rooms_entered"] for r in rs)
    return {
        "n": n, "k": k, "ci": wilson(k, n),
        "per_run": [(run.name, run.commit, sum(_ok(r) for r in run.results), len(run.results))
                    for run in runs],
        "outcomes": outcomes, "death_stage": death_stage,
        "hpr_mean": statistics.mean(per_room) if per_room else 0.0,
        "hpr_p90": _p90(per_room),
        "hpr_pooled": hits / max(rooms, 1),
        "tiers": tiers, "counts": counts,
        "floors": statistics.mean(r["floors_cleared"] for r in rs) if rs else 0.0,
    }


def _per_seed(runs: list[Run]) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for run in runs:
        for r in run.results:
            k, n = out.get(r["seed"], (0, 0))
            out[r["seed"]] = (k + _ok(r), n + 1)
    return out


def _block(title: str, runs: list[Run]) -> list[str]:
    s = _stats(runs)
    lo, hi = s["ci"]
    commits = sorted({run.commit for run in runs})
    lines = [
        f"## {title}",
        "",
        f"- runs: {', '.join(f'`{name}` {k}/{n}' for name, _, k, n in s['per_run'])}",
        f"- commit: {', '.join(f'`{c}`' for c in commits)}"
        + ("  **(mixed commits)**" if len(commits) > 1 else ""),
        f"- success: **{s['k']}/{s['n']} = {s['k'] / max(s['n'], 1):.0%}** "
        f"(95% CI {lo:.0%} to {hi:.0%})",
        f"- floors cleared per run: {s['floors']:.2f}",
        f"- outcomes: {', '.join(f'{k} {v}' for k, v in sorted(s['outcomes'].items()))}; "
        "deaths by stage: "
        + ", ".join(f"stage {k}: {v}" for k, v in sorted(s["death_stage"].items())),
        f"- hits per room: mean {s['hpr_mean']:.2f}, p90 {s['hpr_p90']:.2f} "
        f"(pooled {s['hpr_pooled']:.2f})",
        f"- hits by tier: {', '.join(f'{k} {v}' for k, v in sorted(s['tiers'].items()))}",
        f"- stuck {s['counts'].get('stuck', 0)}, door fails {s['counts'].get('door_failed', 0)}, "
        f"timeouts {s['outcomes'].get('timeout', 0)}",
    ]
    unscored: dict[str, int] = {}
    for run in runs:
        for k, v in (run.unscored or {}).items():
            unscored[k] = unscored.get(k, 0) + v
    if unscored:
        lines.append("- not scored: " + ", ".join(f"{k} {v}" for k, v in sorted(unscored.items())))
    return lines + [""]


def report(base: list[Run], vs: list[Run] | None = None) -> str:
    lines = ["# Eval aggregate", ""]
    lines += _block("Baseline" if vs else "Pooled", base)
    seeds_a = _per_seed(base)
    if not any(run.suite for run in base):
        rules = {r.get("win_rule", "big chest") for run in base + (vs or []) for r in run.results}
        if len(rules) > 1:
            lines += ["**(mixed win rules)** Some of these runs counted the big chest after Isaac "
                      "or Satan as a win and stopped at stage 10; the others play on to the "
                      "game's ending (to stage 11). Success and stages don't compare.", ""]
    if vs is None:
        lines += ["| seed | successes |", "|---|---|"]
        lines += [f"| {seed} | {k}/{n} |" for seed, (k, n) in seeds_a.items()]
        return "\n".join(lines) + "\n"
    lines += _block("Candidate", vs)
    if any(run.suite for run in base):
        lines += ["## Comparison, room by room", ""]
        lines += paired.report(*(paired.rooms_of([(run.suite, run.results) for run in runs])
                                 for runs in (base, vs)))
        return "\n".join(lines) + "\n"
    a, b = _stats(base), _stats(vs)
    p = fisher_p(a["k"], a["n"], b["k"], b["n"])
    lines += [
        "## Comparison",
        "",
        f"- success {a['k']}/{a['n']} vs. {b['k']}/{b['n']}: Fisher exact p = {p:.3f}"
        + (" (not a clear difference)" if p >= 0.05 else ""),
        f"- hits per room (mean of runs): {a['hpr_mean']:.2f} vs. {b['hpr_mean']:.2f}: "
        f"permutation p = {perm_p(_hpr(base), _hpr(vs)):.3f}",
        "",
        "| seed | baseline | candidate |",
        "|---|---|---|",
    ]
    seeds_b = _per_seed(vs)
    for seed in dict.fromkeys([*seeds_a, *seeds_b]):
        ka, na = seeds_a.get(seed, (0, 0))
        kb, nb = seeds_b.get(seed, (0, 0))
        lines.append(f"| {seed} | {ka}/{na} | {kb}/{nb} |")
    return "\n".join(lines) + "\n"


def one_suite(base: list[Run], vs: list[Run] | None = None) -> str | None:
    """The room suite(s) the runs were played on (None for floor evals). Raises
    ValueError when they don't line up: pooled runs must share one suite, and two
    groups must cover the same suites (challenge ids like r001 repeat across suites)."""
    def suites(runs: list[Run]) -> set[str]:
        return {r.suite or "floors" for r in runs}

    a = suites(base)
    if (len(a) > 1 if vs is None else suites(vs) != a) or (len(a) > 1 and "floors" in a):
        names = ", ".join(f"{r.name}: {r.suite or 'floors'}" for r in base + (vs or []))
        raise ValueError(f"these runs come from different room suites ({names}); "
                         "compare groups that cover the same suites, pool runs of one")
    return None if a == {"floors"} else " + ".join(sorted(a))


def layer_note(base: list[Run], vs: list[Run] | None = None) -> str:
    """For floor evals: a line if only one side had the strategy layer (`--no-abilities` and
    everything before 2026-12-23 hadn't). Raises ValueError when one pool mixes both."""
    from eval.suite_id import with_abilities
    kinds = []
    for runs in (base, vs or []):
        rows = [r for run in runs if not run.suite for r in run.results]
        kinds.append(with_abilities(rows) if rows else False)
        if kinds[-1] is None:
            raise ValueError("some of these runs had the strategy layer (abilities) and some "
                             "didn't: don't pool them, compare them with --vs")
    if vs is None or kinds[0] == kinds[1]:
        return ""
    return (f"NOTE: only the {'baseline' if kinds[0] else 'candidate'} had the strategy layer "
            "(abilities), so a difference isn't the fighter's alone.")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Pool and compare eval runs")
    p.add_argument("runs", nargs="+", help="eval/results/<ts> dirs or timestamps")
    p.add_argument("--vs", nargs="+", help="runs to compare against the first group")
    p.add_argument("--out", help="also write the report to this file")
    args = p.parse_args(argv)
    # A shell glob over a baseline folder also matches its notes: skip plain files.
    def runs(xs: list[str]) -> list[Run]:
        return [load_run(x) for x in xs if not Path(x).is_file()]

    a, b = runs(args.runs), runs(args.vs) if args.vs else None
    try:
        suite = one_suite(a, b)
        note = layer_note(a, b)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    if suite:
        print(f"suite: {suite}\n")
    text = report(a, b) + (f"\n{note}\n" if note else "")
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
