"""What each kind of enemy costs, learned from logged fights -> agent/config/danger.toml.

    python -m tools.danger data/eval/<ts>...            # print how well it predicts
    python -m tools.danger data/eval/<ts>... --write    # and write the table

For every fight in the sessions: which enemies were there at the start, and how many half
hearts it cost (intentional damage left out). A fight's expected cost is the sum over its
enemies of a value per (type, variant), fitted as a Poisson regression that pulls rarely
seen enemies towards what their health suggests. agent/danger.py uses it to tell a tough
fight from an easy one. The values belong to the fighter that played: refit after a clearly
better one, on sessions of similar fighters.

The report predicts each run from the others (5 folds) and compares with simpler guesses.
"AUC": how often a fight that cost a heart or more is ranked above one that didn't (0.5 is
chance). "top 25%": the share of all damage in the quarter of the fights ranked worst.
Room suites play the same rooms in every session, which flatters the table; for an honest
number, give it full runs only.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from agent.damage import classify
from agent.danger import CONFIG, Danger
from bridge.logger import read_raw
from tools.names import folder

WORKERS = 4
PRIOR = 1.0             # half hearts' worth of evidence behind the guess from health
FOLDS = 5
STEPS = 150             # of the fit
ENUMS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\The Binding of Isaac Rebirth"
             r"\resources\scripts\enums.lua")


@dataclass
class Fight:
    run: tuple[str, int]
    enemies: list[tuple[int, int, float]]      # type, variant, max hp
    boss: bool = False
    cost: float = 0.0


def fights(session: Path) -> list[Fight]:
    out: list[Fight] = []
    now: Fight | None = None
    run, room, room_type = 0, None, 1
    for rec in read_raw(session):
        m = rec["msg"]
        if rec["dir"] != "in":
            continue
        if m.get("t") == "event":
            name = m.get("name")
            if name in ("game_started", "new_room"):
                run += name == "game_started"
                now = room = None
            elif name == "damage" and now is not None:
                kind = classify(int(m.get("flags", 0)), room_type, m.get("source_type"))
                if kind not in ("intentional", "fake"):
                    now.cost += float(m.get("amount", 0))
        elif m.get("t") == "obs":
            r = m["room"]
            here = (r["stage"], r["list_idx"])
            if here != room:
                room, room_type, now = here, r["type"], None
            if r["clear"] or now is not None:
                continue
            npcs = [e for e in m.get("npcs", []) if e.get("active")]
            if npcs:
                now = Fight((str(session), run),
                            [(e["type"], e["var"], float(e["max_hp"])) for e in npcs],
                            any(e.get("boss") for e in npcs))
                out.append(now)
    return out


def fit(some: list[Fight]) -> Danger:
    kinds = sorted({e[:2] for f in some for e in f.enemies})
    col = {k: i for i, k in enumerate(kinds)}
    x, y = np.zeros((len(some), len(kinds))), np.array([f.cost for f in some])
    hps = defaultdict(list)
    for i, f in enumerate(some):
        for t, v, hp in f.enemies:
            x[i, col[t, v]] += 1
            hps[t, v].append(hp)
    hp = np.array([max(np.mean(hps[k]), 1.0) for k in kinds])

    def misfit(a: float, b: float) -> float:
        mu = np.maximum(x @ (a * hp ** b), 1e-3)
        return float(np.sum(mu - y * np.log(mu)))

    # First the best guess from health alone, then each kind's own value around it.
    a, b = min(((a, b) for a in np.geomspace(0.003, 1, 30) for b in np.linspace(0, 1, 11)),
               key=lambda ab: misfit(*ab))
    prior = a * hp ** b
    value = prior.copy()
    for _ in range(STEPS):
        mu = np.maximum(x @ value, 1e-9)
        value = (PRIOR + value * (x.T @ (y / mu))) / (PRIOR / prior + x.sum(0))
    return Danger({k: float(v) for k, v in zip(kinds, value, strict=True)}, float(a), float(b))


def auc(score: np.ndarray, bad: np.ndarray) -> float:
    _, inv, n = np.unique(score, return_inverse=True, return_counts=True)
    rank = (np.cumsum(n) - (n - 1) / 2)[inv]
    k = bad.sum()
    return float((rank[bad].sum() - k * (k + 1) / 2) / max(k * (len(bad) - k), 1))


def report(some: list[Fight]) -> str:
    runs = {r: i % FOLDS for i, r in enumerate(sorted({f.run for f in some}))}
    fold = np.array([runs[f.run] for f in some])
    cost, boss = np.array([f.cost for f in some]), np.array([f.boss for f in some])
    learned = np.zeros(len(some))
    for k in range(FOLDS):
        table = fit([f for f, j in zip(some, fold, strict=True) if j != k])
        for i in np.nonzero(fold == k)[0]:
            learned[i] = sum(table.value(*e) for e in some[i].enemies)
    scores = {"number of enemies": np.array([len(f.enemies) for f in some], float),
              "their health": np.array([sum(e[2] for e in f.enemies) for f in some]),
              "this table": learned}
    noise = np.random.default_rng(0).random(len(some)) * 1e-6
    out = [f"{len(some)} fights, {len(runs)} runs, {boss.sum()} with a boss", "",
           "normal rooms           AUC   top 25%"]
    n = ~boss
    for name, s in scores.items():
        worst = np.argsort(-(s + noise)[n])[:n.sum() // 4]
        out.append(f"{name:20s} {auc(s[n], cost[n] >= 2):5.2f}   "
                   f"{cost[n][worst].sum() / max(cost[n].sum(), 1):.0%}")
    out += ["", "predicted    fights  mean predicted  mean real  bosses"]
    edges = (0, .1, .25, .5, .75, 1, 1.5, 2.5, np.inf)
    for lo, hi in zip(edges, edges[1:], strict=False):
        m = (learned >= lo) & (learned < hi)
        if m.any():
            out.append(f"{lo:4} - {hi:<4} {m.sum():7d} {learned[m].mean():12.2f} "
                       f"{cost[m].mean():12.2f} {boss[m].mean():8.0%}")
    out += ["", "tough from   normal rooms   their damage   boss fights"]
    for t in (0.5, 0.75, 1.0, 1.5, 2.0):
        m = learned >= t
        out.append(f"{t:6}  {m[n].mean():12.0%} {cost[m & n].sum() / max(cost[n].sum(), 1):14.0%}"
                   f" {m[boss].mean() if boss.any() else 0:13.0%}")
    return "\n".join(out)


def names() -> dict[int, str]:
    """EntityType names from the game's own enums.lua, if it is installed here."""
    if not ENUMS.exists():
        return {}
    text = ENUMS.read_text(encoding="utf-8", errors="replace")
    found = re.findall(r"^\s*ENTITY_(\w+)\s*=\s*(\d+)", text, re.M)
    return {int(n): name for name, n in reversed(found)}


def to_toml(d: Danger, some: list[Fight], sessions: list[Path]) -> str:
    seen = Counter(k for f in some for k in {e[:2] for e in f.enemies})
    name = names()
    lines = [
        "# Written by tools/danger.py, not by hand: half hearts each enemy costs on average.",
        f"# From {len(some)} fights in: " + ", ".join(s.name for s in sessions), "",
        "[from_health]        # enemies not listed: scale * max_hp ^ power",
        f"scale = {d.scale:.4f}", f"power = {d.power:.2f}", "",
        '[cost]               # "type.variant"; how many fights it was in',
    ]
    for (t, v), x in sorted(d.table.items(), key=lambda kv: -kv[1]):
        n = seen[t, v]
        lines.append(f'"{t}.{v}" = {x:.3f}'.ljust(21)
                     + f"# {name.get(t, '?')}, {n} fight{'s' * (n != 1)}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sessions", nargs="+", type=folder)
    p.add_argument("--write", action="store_true", help=f"write {CONFIG.name}")
    args = p.parse_args(argv)
    with ProcessPoolExecutor(min(WORKERS, len(args.sessions))) as pool:
        some = [f for part in pool.map(fights, args.sessions) for f in part]
    if not some:
        raise SystemExit("no fights in there")
    print(report(some))
    if args.write:
        CONFIG.write_text(to_toml(fit(some), some, args.sessions), encoding="utf-8")
        print(f"\nwrote {CONFIG}")


if __name__ == "__main__":
    main()
