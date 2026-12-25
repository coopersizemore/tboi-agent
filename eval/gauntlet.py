"""The gauntlet: runs of 8 rooms on one health bar, in the real game (SPEC §14.4).

    python -m eval.gauntlet --make                         # writes eval/suites/gauntlet.toml
    python -m eval.run_rooms --suite eval/suites/gauntlet.toml --policy runs/<run>
    python -m eval.gauntlet eval/results/<ts> [--vs <later ts>]        # score, compare

The room suites start every room at full health, so they can't show what a bot does with
the health it has left. Here only the first room starts a run. Health and items carry over
from stage 3 to stage 5, items are added at each new floor, and every floor ends with a boss.
A death (or a time limit) ends that gauntlet.

Main measure: rooms cleared out of 8. Second: half hearts lost per room, on the rooms both
sides scored. Both are paired by gauntlet.

This is the second version (12-24, task V11). The first ran from stage 1 to 5 with one boss:
nearly everything was cleared up to the boss (v25 6.8 of 8 rooms), so it couldn't tell good
fighters apart, and some of its rooms had no enemies. Results of the two don't compare.

Rooms and seeds are held out from the other suites. `purpose = "eval"`: never train on it.
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from eval import paired
from eval.catalog import CATALOG, Catalog, chapter
from eval.room_suite import SUITES, draw_items, load_holdout, room_key, write_suite
from tools.names import folder

COUNT = 40
RNG_SEED = 0
# The stage of each leg, and the items given on arriving there: two per floor (treasure room
# and boss), one from the first.
LEGS = (3, 3, 3, 4, 4, 5, 5, 5)
BOSSES = tuple(i for i, s in enumerate(LEGS, 1) if i == len(LEGS) or LEGS[i] != s)
FIRST_ITEMS, FLOOR_ITEMS = 5, 2          # first: what the two floors before would have given
# Not fights: Mirror and Mineshaft floors (no enemies, or the setup fails), and rooms that
# turned out empty or that he left by accident when played (stage, stage type, room).
NO_FIGHT = ("Mirror Room", "Mineshaft", "Knife Piece")
MOM = ("Mom", "Mom (mausoleum)")         # on stage 5 only when two floors are merged into one
BAD_ROOMS = {(5, 4, "d.342"), (5, 4, "d.537"), (2, 0, "d.374"), (2, 5, "d.91")}
HOLDOUT = [SUITES / f"{n}.toml" for n in
           ("rooms", "rooms-wide", "rooms-train", "rooms-wide-train", "rooms-focus-train")]
BROKEN = ("setup_failed", "skipped", "retried", "left", "ended")    # says nothing about the bot


def generate(cat: Catalog, count: int = COUNT, rng_seed: int = RNG_SEED,
             holdout: tuple[set, set] = (set(), set())) -> list[dict]:
    rng = random.Random(rng_seed)
    held_rooms, held_seeds = holdout
    pool = cat.item_pool()
    types: dict[int, list[int]] = {}
    for stage, stype in cat.floors():
        types.setdefault(stage, []).append(stype)
    seeds = {f: {s for s in cat.floor_seeds(*f) if (s, *f) not in held_seeds}
             for f in cat.floors()}
    held_rooms = held_rooms | BAD_ROOMS
    rooms = {(f, boss): [r for r in cat.floor_rooms(*f, boss) if (*f, r.goto) not in held_rooms
                         and not r.name.startswith(NO_FIGHT) and r.name not in MOM]
             for f in cat.floors() for boss in (False, True)}
    used: set[tuple] = set()
    out: list[dict] = []
    for g in range(1, count + 1):
        for _ in range(500):          # floors that have rooms left, and share an uncursed seed
            floor = {s: (s, rng.choice(types[s])) for s in set(LEGS) if types.get(s)}
            if len(floor) < len(set(LEGS)):
                raise ValueError("the catalog lacks a floor the gauntlet needs")
            common = set.intersection(*(seeds[f] for f in floor.values()))
            picks = []
            for leg, stage in enumerate(LEGS, 1):
                f = floor[stage]
                left = [r for r in rooms[f, leg in BOSSES] if (*f, r.goto) not in used
                        and r.goto not in [p.goto for _, p in picks]]
                if not left:
                    break
                picks.append((f, rng.choice(left)))
            if common and len(picks) == len(LEGS):
                break
        else:
            raise ValueError(f"not enough held-out rooms or seeds for gauntlet {g}")
        seed = rng.choice(sorted(common))
        n = FIRST_ITEMS + FLOOR_ITEMS * (len(set(LEGS)) - 1)
        items = draw_items(rng, pool, n)
        for leg, ((stage, stype), room) in enumerate(picks, 1):
            new = 0 if leg > 1 and stage == LEGS[leg - 2] else \
                FIRST_ITEMS if leg == 1 else FLOOR_ITEMS
            given, items = items[:new], items[new:]
            c = {"id": f"g{g:02d}-{leg}", "gauntlet": f"g{g:02d}", "leg": leg,
                 "boss": leg in BOSSES, "depth": chapter(stage), "stage": stage,
                 "stage_type": stype, "seed": seed, "goto": room.goto, "room_type": room.type,
                 "variant": room.variant, "shape": room.shape, "room_name": room.name,
                 "enemies": room.enemies, "items": [int(it["id"]) for it in given],
                 "item_names": [str(it.get("name", "")) for it in given]}
            if not c["boss"]:
                used.add(room_key(c))
            out.append(c)
    return out


# --------------------------------------------------------------------------- scoring

@dataclass
class Played:
    """One gauntlet, played once."""
    cleared: int                 # rooms
    legs: int                    # legs in the suite
    ended: str                   # success, death or timeout
    lost: dict[int, float]       # half hearts lost per scored leg


def _died_unseen(leg: dict, after: dict) -> bool:
    """Scored a win with no health left, and the next leg began like a new run: he had died,
    and the eval (before 12-25, V15) went on in the run a key press started."""
    end, start = leg.get("health_end") or {}, after.get("health_start") or {}
    return (leg["outcome"] == "success" and bool(end) and not end["hearts"] and not end["soul"]
            and (start.get("hearts"), start.get("max_hearts"), start.get("soul")) == (6, 6, 0))


def played(rows: list[dict], legs: int = len(LEGS)) -> dict[str, list[Played]]:
    """Every gauntlet played to its end, by id. One cut short by the setup or by the user is
    left out: it says nothing about the bot."""
    out: dict[str, list[Played]] = {}
    cur: list[dict] = []
    dead = False

    def close() -> None:
        if not cur:
            return
        last = cur[-1]["outcome"]
        if last in BROKEN or (last in ("success", "empty") and cur[-1]["leg"] < legs):
            return
        n = sum(r["outcome"] == "success" for r in cur)
        out.setdefault(cur[0]["gauntlet"], []).append(Played(
            n, legs, "success" if last == "empty" else last,
            {r["leg"]: float(r["half_hearts_lost"]) for r in cur if r["outcome"] != "empty"}))

    for r in rows:
        if "gauntlet" not in r:
            raise SystemExit("not a gauntlet eval: use eval.aggregate for room suites")
        if r["leg"] == 1:
            close()
            cur, dead = [], False
        elif cur and not dead and _died_unseen(cur[-1], r):
            cur[-1], dead = {**cur[-1], "outcome": "death"}, True
        if not dead:
            cur.append(r)
    close()
    return out


@dataclass
class Row:
    key: str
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
class Result:
    gauntlets: int               # on both sides, when comparing
    rows: list[Row]

    def row(self, key: str) -> Row:
        return next(r for r in self.rows if r.key == key)

    def to_json(self) -> dict:
        return asdict(self)


def _mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


def _finished(ps: list[Played]) -> float:
    return 100 * _mean(p.ended == "success" for p in ps)


NAMES = [("rooms", "rooms cleared of 8", 1, 2), ("lost", "half hearts lost per room", -1, 2),
         ("finished", "% finished", 1, 0)]


def measure(side: dict[str, list[Played]]) -> Result:
    if not side:
        raise SystemExit("no gauntlet was played to its end")
    every = [p for ps in side.values() for p in ps]
    lost = [v for p in every for v in p.lost.values()]
    values = [_mean(p.cleared for p in every), _mean(lost) if lost else 0.0, _finished(every)]
    return Result(len(side), [Row(k, name, better, digits, None, v) for (k, name, better, digits), v
                              in zip(NAMES, values, strict=True)])


def compare(base: dict[str, list[Played]], cand: dict[str, list[Played]]) -> Result:
    shared = [g for g in base if g in cand]
    if not shared:
        raise SystemExit("no gauntlet was played on both sides")
    rows = []

    def add(i: int, a: list[float], b: list[float]) -> None:
        d = paired.compare(a, b)
        key, name, better, digits = NAMES[i]
        rows.append(Row(key, name, better, digits, d.base, d.cand, d.diff, d.lo, d.hi, d.p))

    add(0, [_mean(p.cleared for p in base[g]) for g in shared],
        [_mean(p.cleared for p in cand[g]) for g in shared])
    a, b = [], []
    for g in shared:
        both = {n for p in base[g] for n in p.lost} & {n for p in cand[g] for n in p.lost}
        if both:
            for side, out in ((base[g], a), (cand[g], b)):
                out.append(_mean(_mean(p.lost[n] for p in side if n in p.lost) for n in both))
    if a:
        add(1, a, b)
    add(2, [_finished(base[g]) for g in shared], [_finished(cand[g]) for g in shared])
    return Result(len(shared), rows)


def load(dirs: list[Path]) -> dict[str, list[Played]]:
    out: dict[str, list[Played]] = {}
    prints = set()
    for d in dirs:
        rows = [json.loads(x) for x in
                (d / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        prints |= {r.get("suite_fp") for r in rows}
        for g, ps in played(rows).items():
            out.setdefault(g, []).extend(ps)
    if len(prints) > 1:
        raise SystemExit("these evals played different versions of the gauntlet")
    return out


def fingerprints(dirs: list[Path]) -> set[str]:
    return {json.loads(x).get("suite_fp", "") for d in dirs for x in
            (d / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()}


def report(a: list[Path], b: list[Path] | None = None) -> Result:
    if not b:
        return measure(load(a))
    if fingerprints(a) != fingerprints(b):
        raise SystemExit("the two sides played different versions of the gauntlet")
    return compare(load(a), load(b))


def table(r: Result) -> list[str]:
    from eval.budget import _num
    from eval.run_report import _table
    if r.rows[0].base is None:
        return [f"{r.gauntlets} gauntlets.", "",
                *_table(["measure", "value"], [[x.name, _num(x.cand, x.digits)] for x in r.rows])]
    return [f"{r.gauntlets} gauntlets played by both sides.", "", *_table(
        ["measure", "before", "after", "difference (95% interval)", "p"],
        [[x.name, _num(x.base, x.digits), _num(x.cand, x.digits),
          f"{_num(x.diff, x.digits, True)} ({_num(x.lo, x.digits, True)} to "
          f"{_num(x.hi, x.digits, True)})", f"{x.p:.3f}"] for x in r.rows])]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Runs of 8 rooms on one health bar")
    ap.add_argument("results", nargs="*", type=folder, help="gauntlet eval/results/<ts> dirs")
    ap.add_argument("--vs", nargs="+", type=folder, help="later evals to compare with these")
    ap.add_argument("--make", action="store_true", help="write the suite instead")
    ap.add_argument("--count", type=int, default=COUNT, help="with --make: number of gauntlets")
    ap.add_argument("--rng", type=int, default=RNG_SEED, help="with --make: generator seed")
    ap.add_argument("--name", default="gauntlet", help="with --make: eval/suites/<name>.toml")
    args = ap.parse_args(argv)
    if args.make:
        cs = generate(Catalog.load(CATALOG), args.count, args.rng,
                      load_holdout([str(p) for p in HOLDOUT if p.exists()]))
        path = SUITES / f"{args.name}.toml"
        write_suite(path, args.name, "eval", args.rng, cs, "eval/catalog/catalog.json")
        print(f"wrote {args.count} gauntlets ({len(cs)} rooms) to {path}")
    elif args.results:
        print("\n".join(table(report(args.results, args.vs))))
    else:
        ap.error("give results dirs, or --make")


if __name__ == "__main__":
    main()
