"""Judges an eval by its protocol's rule (eval/protocols.toml), in words and numbers.

`judge` compares a candidate's results with a baseline's: one main measure decides
(better, worse or unclear), the others say where a difference comes from. A protocol can name
a guard as well: a candidate that is clearly worse there is worse, whatever the main measure says.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from eval import paired

ALPHA = 0.05
N_BOOT = 20000                   # the first look's limit is p < 0.0005: 4000 can't show that well
NOT_PLAYED = ("seed_failed", "skipped")


@dataclass
class Verdict:
    call: str                    # better | worse | unclear
    text: str                    # one or two sentences
    main: dict                   # key, name, base, cand, diff, lo, hi, p, better, digits
    lines: list[dict] = field(default_factory=list)       # all measures, the main one included
    note: str = ""               # what was compared

    def to_json(self) -> dict:
        return dict(vars(self))


def _row(key: str, name: str, better: int, digits: int, d: paired.Diff, owner: str = "") -> dict:
    return {"key": key, "name": name, "better": better, "digits": digits, "base": d.base,
            "cand": d.cand, "diff": d.diff, "lo": d.lo, "hi": d.hi, "p": d.p, "owner": owner}


def direction(row: dict, limit: float = ALPHA) -> str:
    if row.get("p") is None or not row.get("better") or row["p"] >= limit or not row["diff"]:
        return "unclear"
    return "better" if (row["diff"] > 0) == (row["better"] > 0) else "worse"


def _say(row: dict, call: str, limit: float) -> str:
    n = row["digits"]
    s = (f"{row['name'][0].upper()}{row['name'][1:]}: {row['cand']:.{n}f} against "
         f"{row['base']:.{n}f}")
    if call == "unclear":
        lo, hi = (row["lo"], row["hi"]) if row["better"] > 0 else (-row["hi"], -row["lo"])
        parts = [f"{abs(v):.{n}f} {'better' if v > 0 else 'worse'}" for v in (lo, hi)]
        return (f"{s}. No clear difference (p = {row['p']:.3f}, limit {limit:g}): the true one "
                f"is likely between {parts[0]} and {parts[1]}.")
    return f"{s}. Clearly {call} (p = {row['p']:.3f}, limit {limit:g})."


def _decide(lines: list[dict], limit: float, note: str) -> Verdict:
    call = direction(lines[0], limit)
    return Verdict(call, _say(lines[0], call, limit), lines[0], lines, note)


def _guarded(lines: list[dict], main: str, guard: str | None, limit: float,
             note: str) -> Verdict:
    """The line `main` decides, unless `guard` is clearly worse."""
    first = next(r for r in lines if r["key"] == main)
    v = _decide([first, *(r for r in lines if r is not first)], limit, note)
    g = next((r for r in lines if r["key"] == guard), None)
    if g and direction(g, limit) == "worse" and v.call != "worse":
        v.text = f"{_say(g, 'worse', limit)} That counts although: {v.text}"
        v.call, v.main = "worse", g
    return v


def judge_rooms(base: list[Path], cand: list[Path], limit: float = ALPHA) -> Verdict:
    from eval.aggregate import load_run
    a, b = (paired.rooms_of([(r.suite, r.results) for r in map(load_run, map(str, dirs))])
            for dirs in (base, cand))
    shared = [k for k in a if k in b]
    if not shared:
        raise ValueError("no room was scored on both sides")

    def diff(attr: str, keys: list) -> paired.Diff:
        return paired.compare(*[[paired._mean(getattr(s[k], attr)) for k in keys]
                                for s in (a, b)])

    lines = [_row("hits", "hits per room", -1, 2, diff("hits", shared)),
             _row("clears", "share of rooms cleared", 1, 2, diff("clears", shared))]
    for boss, name in ((False, "normal"), (True, "boss")):
        keys = [k for k in shared if a[k].boss == boss]
        if keys:
            lines.append(_row(f"hits_{name}", f"hits per {name} room", -1, 2, diff("hits", keys)))
    v = _decide(lines, limit, f"{len(shared)} rooms, each compared with itself")
    clears = direction(lines[1], limit)
    if clears == "worse" and v.call != "worse":        # fewer rooms cleared counts, too
        v.call, v.main = "worse", lines[1]
        v.text = _say(lines[1], "worse", limit)
    return v


def judge_gauntlet(base: list[Path], cand: list[Path], limit: float = ALPHA) -> Verdict:
    from eval import gauntlet
    r = gauntlet.report(base, cand)
    return _decide([vars(x) for x in r.rows], limit,
                   f"{r.gauntlets} gauntlets played by both sides")


def stage_rows(dirs: list[Path]) -> list[tuple[str, float]]:
    from eval.triage import read_results
    return [(str(r["seed"]).replace(" ", "").upper(), float(r["stage_reached"]))
            for d in dirs for r in read_results(d) if r["outcome"] not in NOT_PLAYED]


def same_layer(base: list[Path], cand: list[Path]) -> None:
    """Raises if one side had the strategy layer and the other didn't: the verdict is meant to
    be about the fighter."""
    from eval.suite_id import with_abilities
    from eval.triage import read_results
    a, b = (with_abilities([r for d in dirs for r in read_results(d)]) for dirs in (base, cand))
    if a is None or b is None or a != b:
        name = {True: "with", False: "without", None: "partly with"}
        raise ValueError(f"the baseline played {name[a]} the strategy layer (abilities), the "
                         f"candidate {name[b]}")


def shared_seeds(base: list[Path], cand: list[Path]) -> int:
    return len({s for s, _ in stage_rows(base)} & {s for s, _ in stage_rows(cand)})


def look(base: list[Path], cand: list[Path], limit: float, layers: bool = False) -> Verdict:
    """Stage reached in full runs, from the results files alone (fast: no logs). `layers`:
    the strategy layer is what is being compared, so the sides may differ in it."""
    if not layers:
        same_layer(base, cand)
    a, b = dict(stage_rows(base)), dict(stage_rows(cand))
    shared = [s for s in b if s in a]
    if not shared:
        raise ValueError("no seed was played on both sides")
    d = paired.compare([a[s] for s in shared], [b[s] for s in shared])
    return _decide([_row("stage", "stage reached", 1, 2, d, "all")], limit,
                   f"{len(shared)} seeds played by both sides")


def judge_budget(base: list[Path], cand: list[Path], limit: float = ALPHA,
                 layers: bool = False, line: str = "stage",
                 guard: str | None = None) -> Verdict:
    """`line` decides (a key of budget.LINES): each part of the bot by what it is responsible
    for, which shows a change much sooner than stage reached does."""
    from eval import budget
    from eval import run_report as RR
    if not layers:
        same_layer(base, cand)
    b = budget.compare(RR.load_group(base).runs, RR.load_group(cand).runs, N_BOOT)
    rows = b.to_json()["rows"]
    if b.pairs:                  # the same test as in `look`
        i = next(i for i, r in enumerate(rows) if r["key"] == "stage")
        rows[i] = look(base, cand, limit, layers).main
    note = (f"{b.pairs} seeds played by both sides" if b.pairs else
            f"{b.n_base} runs against {b.n_cand}, on different seeds")
    return _guarded(rows, line, guard, limit, note)


JUDGES = {"rooms": judge_rooms, "gauntlet": judge_gauntlet, "budget": judge_budget}


def judge(measure: str, base: list[Path], cand: list[Path], limit: float = ALPHA,
          **options) -> Verdict:
    return JUDGES[measure](base, cand, limit, **options)


def markdown(title: str, v: Verdict) -> str:
    from eval.budget import _num
    from eval.run_report import _table
    rows = [[r["name"], _num(r["base"], r["digits"]), _num(r["cand"], r["digits"]),
             f"{_num(r['diff'], r['digits'], True)} ({_num(r['lo'], r['digits'], True)} to "
             f"{_num(r['hi'], r['digits'], True)})",
             "-" if r["p"] is None else f"{r['p']:.3f}", direction(r)] for r in v.lines]
    return "\n".join([f"## {title}: {v.call}", "", v.text, "", v.note + ".", "", *_table(
        ["measure", "baseline", "candidate", "difference (95% interval)", "p", ""], rows)])
