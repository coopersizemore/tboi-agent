"""Compare two groups of room-eval runs room by room.

Rooms differ far more from each other than repeats of one room do, and both groups
play the same rooms. A pooled test (Fisher on all trials) counts the spread between
rooms as noise and so misses most real differences; here each room is compared with
itself. docs/spikes.md ("Paired room evals") has the measured power of both.

For every room scored on both sides, the group's runs of it are averaged, and the
differences (candidate minus baseline) are tested over rooms:
- p: sign-flip test. If the groups were equal, each room's difference would be as
  likely to have either sign. For clears with one run per side this is McNemar's
  exact test.
- 95% interval: bootstrap over rooms.
The room is the unit, so repeats of a room don't count as new evidence, and the two
sides may have different numbers of runs.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

N_RESAMPLE = 10000

# (suite, challenge id, goto, run seed): ids repeat across suites, and the last two
# keep rooms of an unrecognized suite from pairing by id alone.
RoomKey = tuple[str, str, str, str]


@dataclass
class Room:
    boss: bool
    clears: list[int]
    hits: list[float]


@dataclass
class Diff:
    """Mean over rooms on each side, and their difference (candidate - baseline)."""
    base: float
    cand: float
    diff: float
    lo: float
    hi: float
    p: float
    up: int      # rooms where the candidate's value is higher
    down: int    # ... and lower


def rooms_of(suites_and_rows: list[tuple[str | None, list[dict]]]) -> dict[RoomKey, Room]:
    """Scored result rows of one group, given as (suite, rows) per run, by room."""
    out: dict[RoomKey, Room] = {}
    for suite, rows in suites_and_rows:
        for r in rows:
            key = (suite or "", r["seed"], r.get("goto") or "", r.get("run_seed") or "")
            room = out.setdefault(key, Room(bool(r.get("boss")), [], []))
            room.clears.append(int(r["outcome"] == "success"))
            room.hits.append(r["hits_total"])
    return out


def sign_flip_p(d: np.ndarray, n: int = N_RESAMPLE, seed: int = 0) -> float:
    """Two-sided p-value for "the mean of these per-room differences is zero"."""
    d = np.asarray(d, float)
    d = d[d != 0]                      # a zero stays zero under any flip
    if len(d) == 0:
        return 1.0
    signs = np.random.default_rng(seed).integers(0, 2, (n, len(d))) * 2 - 1
    extreme = np.abs(signs @ d) >= abs(d.sum()) - 1e-9
    return float((extreme.sum() + 1) / (n + 1))


def bootstrap_ci(d: np.ndarray, n: int = N_RESAMPLE, seed: int = 0) -> tuple[float, float]:
    """95% interval for the mean per-room difference, resampling rooms."""
    d = np.asarray(d, float)
    means = d[np.random.default_rng(seed).integers(0, len(d), (n, len(d)))].mean(1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo), float(hi)


def compare(base: list[float], cand: list[float]) -> Diff:
    """Per-room means of the two groups, in the same room order."""
    a, b = np.asarray(base, float), np.asarray(cand, float)
    d = b - a
    lo, hi = bootstrap_ci(d)
    return Diff(float(a.mean()), float(b.mean()), float(d.mean()), lo, hi, sign_flip_p(d),
                int((d > 1e-9).sum()), int((d < -1e-9).sum()))


def _mean(xs: list) -> float:
    return sum(xs) / len(xs)


def _signed(x: float, digits: int) -> str:
    return f"{round(x, digits) + 0.0:+.{digits}f}"      # + 0.0: no "-0.0"


def report(base: dict[RoomKey, Room], cand: dict[RoomKey, Room]) -> list[str]:
    """Markdown lines: the paired tests, then the rooms that differ."""
    shared = [k for k in base if k in cand]
    if not shared:
        return ["- no room was scored on both sides: nothing to pair", ""]
    many = len({k[0] for k in shared}) > 1

    def name(k: RoomKey) -> str:
        return f"{k[0]} {k[1]}" if many else k[1]

    groups = [("all", shared),
              ("normal", [k for k in shared if not base[k].boss]),
              ("boss", [k for k in shared if base[k].boss])]
    if many:
        groups += [(s, [k for k in shared if k[0] == s])
                   for s in dict.fromkeys(k[0] for k in shared)]
    lines = ["| rooms | n | measure | baseline | candidate | difference (95% interval) "
             "| rooms up / down | p |", "|---|---|---|---|---|---|---|---|"]
    for label, keys in groups:
        if not keys:
            continue
        c = compare([_mean(base[k].clears) for k in keys], [_mean(cand[k].clears) for k in keys])
        h = compare([_mean(base[k].hits) for k in keys], [_mean(cand[k].hits) for k in keys])
        for measure, d, a, b, diff in (
                ("cleared", c, f"{c.base:.1%}", f"{c.cand:.1%}",
                 f"{_signed(100 * c.diff, 1)} points "
                 f"({_signed(100 * c.lo, 1)} to {_signed(100 * c.hi, 1)})"),
                ("hits per room", h, f"{h.base:.2f}", f"{h.cand:.2f}",
                 f"{_signed(h.diff, 2)} ({_signed(h.lo, 2)} to {_signed(h.hi, 2)})")):
            p = "< 0.001" if d.p < 0.001 else f"{d.p:.3f}"
            lines.append(f"| {label} | {len(keys)} | {measure} | {a} | {b} | {diff} "
                         f"| {d.up} / {d.down} | {p} |")
    lines.append("")
    alone = [("baseline", [k for k in base if k not in cand]),
             ("candidate", [k for k in cand if k not in base])]
    for side, keys in alone:
        if keys:
            lines.append(f"- scored only in the {side}, left out: "
                         + ", ".join(name(k) for k in keys))
    if any(keys for _, keys in alone):
        lines.append("")

    def cells(k: RoomKey) -> tuple[str, ...]:
        a, b = base[k], cand[k]
        return (f"{sum(a.clears)}/{len(a.clears)}", f"{sum(b.clears)}/{len(b.clears)}",
                f"{_mean(a.hits):.1f}", f"{_mean(b.hits):.1f}")

    def differs(k: RoomKey) -> bool:
        a, b = base[k], cand[k]
        return _mean(a.clears) != _mean(b.clears) or _mean(a.hits) != _mean(b.hits)

    rows = sorted((k for k in shared if differs(k)),
                  key=lambda k: _mean(cand[k].hits) - _mean(base[k].hits))
    lines += [f"Rooms that differ ({len(rows)} of {len(shared)}), biggest drop in hits first:", "",
              "| room | cleared, baseline | cleared, candidate | hits, baseline "
              "| hits, candidate |", "|---|---|---|---|---|"]
    lines += [f"| {name(k)}{' (boss)' if base[k].boss else ''} | " + " | ".join(cells(k)) + " |"
              for k in rows]
    return lines
