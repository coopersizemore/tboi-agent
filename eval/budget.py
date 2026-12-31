"""The health budget of full runs (SPEC §14.4): which part of the bot changed, and by how much.

A run lasts as long as his health does, so each part of the bot is judged on its own line:
the fighter on what fights cost, the controller on what is lost outside them, the planner on
what is found. Stage reached and rooms per run are the total.

    python -m eval.budget eval/results/<ts> [--vs <later ts>]

Later stages cost about twice as much per fight, so a bot that gets further looks worse on a
plain average. The fighter's line is therefore taken at a fixed mix of stages (MIX).

Two groups are compared pair by pair on the seeds both played (when there are at least
MIN_PAIRS), otherwise as independent runs. p: runs swap sides at random, within their pair if
paired. The interval resamples pairs, or the runs of each side.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass

import numpy as np

from eval import run_report as RR
from eval.counting import boss_fights
from tools.names import folder

N_BOOT = 4000
MIN_PAIRS = 10
BUCKETS = 5                      # stages 1, 2, 3, 4, 5 and later
# Share of normal fights per stage bucket: v22's 53 endless runs (`endless-ppo-v22`). Fixed,
# so that numbers from different evals can be put side by side.
MIX = np.array([0.248, 0.250, 0.234, 0.145, 0.123])
# Boss fights among all fights: 225 endless runs of v25, v27 and v28 with the strategy layer
# (12-27). Fixed for the same reason.
BOSS_SHARE = 0.085

_F = {k: i for i, k in enumerate(
    ["one", "stage", "rooms", "floors", "stuck", "boss_n", "boss_lost", "out_lost", "gained",
     "low_near", "low_steps", "high_near", "high_steps", "steps"])}
_N, _L = len(_F), len(_F) + BUCKETS          # normal fights and what they cost, per bucket
WIDTH = _L + BUCKETS


def features(r: RR.RunLog) -> np.ndarray:
    """What one run adds to each sum below."""
    x = np.zeros(WIDTH)

    def add(k: str, v: float) -> None:
        x[_F[k]] += v

    add("one", 1)
    add("stage", r.stage)
    add("rooms", len(r.visits))
    add("floors", len({v.stage for v in r.visits}))
    add("stuck", r.outcome == "stuck")
    add("gained", sum(r.gained.values()))
    add("steps", r.steps)
    for v in r.visits:
        b = min(max(v.stage, 1), BUCKETS) - 1
        if RR._is_boss_fight(v):
            continue                     # counted below, once per boss room
        elif RR._is_fight(v):
            x[_N + b] += 1
            group = "low" if v.hp_in <= RR.LOW_HEALTH else "high" if v.hp_in >= 7 else ""
            if group:
                add(f"{group}_near", v.near_steps)
                add(f"{group}_steps", v.fight_steps)
    add("boss_n", len(boss_fights(r.visits)))
    for h in r.hits:
        v = r.visits[h.visit]
        fight = h.area in ("normal", "boss", "approach")
        if fight and RR._is_boss_fight(v):
            add("boss_lost", h.amount)
        elif fight and RR._is_fight(v):
            x[_L + min(max(v.stage, 1), BUCKETS) - 1] += h.amount
        else:
            add("out_lost", h.amount)
    return x


def _ratio(num: str, den: str, scale: float = 1.0) -> Callable[[np.ndarray], np.ndarray]:
    def f(s: np.ndarray) -> np.ndarray:
        d = s[..., _F[den]]
        return np.where(d > 0, scale * s[..., _F[num]] / np.where(d > 0, d, 1), np.nan)
    return f


def _fight(s: np.ndarray) -> np.ndarray:
    n, lost = s[..., _N:_N + BUCKETS], s[..., _L:_L + BUCKETS]
    w = MIX * (n > 0)
    total = w.sum(-1)
    v = (w * lost / np.where(n > 0, n, 1)).sum(-1)
    return np.where(total > 0, v / np.where(total > 0, total, 1), np.nan)


def _all_fights(s: np.ndarray) -> np.ndarray:
    """What the fighter is judged by: one number for everything it does."""
    n = s[..., _F["boss_n"]]
    boss = np.where(n > 0, s[..., _F["boss_lost"]] / np.where(n > 0, n, 1), np.nan)
    return (1 - BOSS_SHARE) * _fight(s) + BOSS_SHARE * boss


@dataclass(frozen=True)
class Line:
    key: str
    owner: str
    name: str
    better: int                  # +1: more is better, -1: less is better, 0: neither
    value: Callable[[np.ndarray], np.ndarray]
    digits: int = 2


LINES = [
    Line("fights", "fighter", "half hearts lost per fight, bosses included, fixed mix", -1,
         _all_fights, 3),
    Line("fight", "fighter", "half hearts lost per normal fight, fixed stage mix", -1, _fight),
    Line("boss", "fighter", "half hearts lost per boss fight", -1, _ratio("boss_lost", "boss_n")),
    Line("outside", "controller", "half hearts lost outside fights, per 10 rooms", -1,
         _ratio("out_lost", "rooms", 10)),
    Line("gained", "planner", "half hearts gained per floor", 1, _ratio("gained", "floors")),
    Line("stage", "all", "stage reached", 1, _ratio("stage", "one")),
    Line("rooms", "all", "rooms per run", 1, _ratio("rooms", "one"), 1),
    Line("stuck", "controller", "stuck runs, per 100", -1, _ratio("stuck", "one", 100), 0),
    Line("near_low", "fighter", "% of fight steps within 1.5 tiles, entered at 3 half hearts "
         "or less", 0, _ratio("low_near", "low_steps", 100), 1),
    Line("near_high", "fighter", "... entered at 7 or more", 0,
         _ratio("high_near", "high_steps", 100), 1),
]
BY_KEY = {x.key: x for x in LINES}


@dataclass
class Row:
    key: str
    owner: str
    name: str
    better: int
    digits: int
    base: float | None
    cand: float
    diff: float | None = None
    lo: float | None = None
    hi: float | None = None
    p: float | None = None


@dataclass
class Budget:
    n_base: int
    n_cand: int
    pairs: int                   # seeds played on both sides, if compared pair by pair
    rows: list[Row]

    def row(self, key: str) -> Row:
        return next(r for r in self.rows if r.key == key)

    def to_json(self) -> dict:
        d = asdict(self)
        for r in d["rows"]:
            for k, v in r.items():
                if isinstance(v, float) and not np.isfinite(v):
                    r[k] = None
        return d


def pairs(a: list[RR.RunLog], b: list[RR.RunLog]) -> list[tuple[int, int]]:
    """Runs of the same seed, each used once."""
    free: dict[str, list[int]] = {}
    for j, r in enumerate(b):
        free.setdefault(r.seed.replace(" ", "").upper(), []).append(j)
    out = []
    for i, r in enumerate(a):
        js = free.get(r.seed.replace(" ", "").upper())
        if js:
            out.append((i, js.pop(0)))
    return out


def measure(runs: list[RR.RunLog]) -> Budget:
    s = np.sum([features(r) for r in runs], 0)
    return Budget(0, len(runs), 0, [Row(x.key, x.owner, x.name, x.better, x.digits, None,
                                        float(x.value(s))) for x in LINES])


def compare(base: list[RR.RunLog], cand: list[RR.RunLog], n: int = N_BOOT,
            seed: int = 0) -> Budget:
    xa, xb = (np.array([features(r) for r in g]) for g in (base, cand))
    pr = pairs(base, cand)
    paired = len(pr) >= MIN_PAIRS
    if paired:
        xa, xb = xa[[i for i, _ in pr]], xb[[j for _, j in pr]]
    na, nb = len(xa), len(xb)
    rng = np.random.default_rng(seed)
    if paired:
        w = rng.multinomial(na, np.full(na, 1 / na), n).astype(float)
        boot_a, boot_b = w @ xa, w @ xb
        flip = rng.integers(0, 2, (n, na)).astype(float)
        perm_a = (1 - flip) @ xa + flip @ xb
        perm_b = flip @ xa + (1 - flip) @ xb
    else:
        boot_a = rng.multinomial(na, np.full(na, 1 / na), n) @ xa
        boot_b = rng.multinomial(nb, np.full(nb, 1 / nb), n) @ xb
        x = np.concatenate([xa, xb])
        order = rng.permuted(np.tile(np.arange(na + nb) < na, (n, 1)), axis=1).astype(float)
        perm_a, perm_b = order @ x, (1 - order) @ x
    rows = []
    for line in LINES:
        a, b = float(line.value(xa.sum(0))), float(line.value(xb.sum(0)))
        row = Row(line.key, line.owner, line.name, line.better, line.digits, a, b)
        if np.isfinite(a) and np.isfinite(b):
            d = line.value(boot_b) - line.value(boot_a)
            row.diff = b - a
            row.lo, row.hi = (float(q) for q in np.nanpercentile(d, [2.5, 97.5]))
            null = line.value(perm_b) - line.value(perm_a)
            null = null[np.isfinite(null)]
            row.p = float(((np.abs(null) >= abs(row.diff) - 1e-9).sum() + 1) / (len(null) + 1))
        rows.append(row)
    return Budget(na, nb, len(pr) if paired else 0, rows)


# --------------------------------------------------------------------------- text

def _num(v: float | None, digits: int, sign: bool = False) -> str:
    if v is None or not np.isfinite(v):
        return "-"
    return f"{round(v, digits) + 0.0:{'+' if sign else ''}.{digits}f}"


def table(b: Budget) -> list[str]:
    """Markdown lines."""
    if b.n_base == 0:
        return [f"{b.n_cand} runs.", "",
                *RR._table(["whose", "line", "value"],
                           [[r.owner, r.name, _num(r.cand, r.digits)] for r in b.rows])]
    how = (f"{b.pairs} seeds played by both sides, compared pair by pair." if b.pairs else
           f"{b.n_base} runs against {b.n_cand}, different seeds.")
    rows = [[r.owner, r.name, _num(r.base, r.digits), _num(r.cand, r.digits),
             f"{_num(r.diff, r.digits, True)} ({_num(r.lo, r.digits, True)} to "
             f"{_num(r.hi, r.digits, True)})", "-" if r.p is None else f"{r.p:.3f}"]
            for r in b.rows]
    return [how, "", *RR._table(["whose", "line", "before", "after",
                                 "difference (95% interval)", "p"], rows)]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Health budget of full runs, and what changed")
    ap.add_argument("results", nargs="+", type=folder,
                    help="floor or endless eval/results/<ts> dirs")
    ap.add_argument("--vs", nargs="+", type=folder,
                    help="later runs to compare with the first group")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args(argv)
    a = RR.load_group(args.results).runs
    b = compare(a, RR.load_group(args.vs).runs) if args.vs else measure(a)
    print(json.dumps(b.to_json()) if args.json else "\n".join(table(b)))


if __name__ == "__main__":
    main()
