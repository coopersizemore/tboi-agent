"""Generate a room-eval suite from the catalog (deterministic for a given --rng).

    python -m eval.room_suite --name rooms --rng 0                        # eval suite
    python -m eval.room_suite --name rooms-train --purpose train --rng 1 \\
        --holdout eval/suites/rooms.toml                                  # for your demos
    -> eval/suites/<name>.toml

Each challenge is one room: a random depth N (1 Basement, 2 Caves, 3 Depths),
a random normal room seen on that depth's floors (every `--boss-every`th
challenge a random boss room instead), 2*N random items with at most one
active, and a seed whose floor at that depth has no curse. A `--holdout` suite's
rooms and seeds are never reused, so demos on a training suite stay off the eval.

`--floors full` draws from every catalogued floor instead (alt floors, Womb,
Blue Womb, Sheol/Cathedral, Dark Room/Chest): challenge i goes to chapter
((i - 1) mod 6) + 1 (eval/catalog.py `chapter`), so chapters are equally
represented, then a random floor of that chapter (e.g. Caves, Flooded Caves or
Mines), room and seed. Its `depth` is the chapter (items: 2 per chapter) and
it records `stage_type`; the eval stages it with the console letter.
"""

from __future__ import annotations

import argparse
import json
import random
import time
import tomllib
from pathlib import Path

from eval.catalog import CATALOG, DEPTH_STAGE, ITEM_ACTIVE, Catalog, RoomEntry, chapter

SUITES = Path(__file__).parent / "suites"
ROOM_STEPS = 1800      # 2 min of decisions for a normal room
BOSS_STEPS = 3600      # 4 min for a boss
ENTER_STEPS = 300      # 20 s for restart -> seed -> stage -> goto


def draw_items(rng: random.Random, pool: list[dict], n: int, max_active: int = 1) -> list[dict]:
    """n distinct items from the pool, at most `max_active` of them active."""
    out: list[dict] = []
    candidates = list(pool)
    rng.shuffle(candidates)
    for it in candidates:
        if len(out) == n:
            break
        actives = sum(int(x["type"]) == ITEM_ACTIVE for x in out)
        if int(it["type"]) == ITEM_ACTIVE and actives >= max_active:
            continue
        out.append(it)
    if len(out) < n:
        raise ValueError(f"item pool too small for {n} items")
    return out


def load_holdout(paths: list[str]) -> tuple[set[tuple], set]:
    """(rooms, seeds) to leave out. Seeds come both as plain strings (the classic
    generator keeps a seed off every depth) and as (seed, stage, stage_type): the full
    generator holds a seed out only on that floor, since one harvest run shares its
    seed across all 43 floors and a seed on another floor is another floor."""
    rooms: set[tuple] = set()
    seeds: set = set()
    for p in paths:
        with open(p, "rb") as f:
            suite = tomllib.load(f)
        for c in suite.get("challenge", []):
            rooms.add(room_key(c))
            seeds.add(str(c["seed"]))
            seeds.add((str(c["seed"]), int(c["stage"]), int(c.get("stage_type", 0))))
    return rooms, seeds


def room_key(c: dict) -> tuple[int, int, str]:
    """A room's identity for holdouts: `goto d.N` means different rooms on different floors."""
    return int(c["stage"]), int(c.get("stage_type", 0)), str(c["goto"])


def generate_full(cat: Catalog, count: int, rng_seed: int, boss_every: int = 5,
                  items_per_depth: int = 2, holdout: tuple[set, set] = (set(), set()),
                  use_blocklist: bool = True) -> list[dict]:
    """Challenges spread evenly over the run's chapters, from every catalogued floor."""
    rng = random.Random(rng_seed)
    held_rooms, held_seeds = holdout
    pool = cat.item_pool(use_blocklist)
    floors: dict[tuple[int, bool], list[tuple[int, int, list[RoomEntry], list[str]]]] = {}
    for stage, stype in cat.floors():
        seeds = [s for s in cat.floor_seeds(stage, stype) if (s, stage, stype) not in held_seeds]
        if not seeds:
            continue
        for boss in (False, True):
            rooms = [r for r in cat.floor_rooms(stage, stype, boss)
                     if (stage, stype, r.goto) not in held_rooms]
            if rooms:
                floors.setdefault((chapter(stage), boss), []).append((stage, stype, rooms, seeds))
    chapters = sorted({ch for ch, _ in floors})
    if not chapters:
        raise ValueError("no rooms or seeds left in the catalog")
    out = []
    for i in range(1, count + 1):
        boss = boss_every > 0 and i % boss_every == 0
        ch = chapters[(i - 1) % len(chapters)]
        options = floors.get((ch, boss)) or [f for (c2, b), fs in floors.items()
                                             if b == boss for f in fs]
        if not options:
            raise ValueError(f"no {'boss' if boss else 'normal'} rooms left in the catalog")
        stage, stype, rooms, seeds = rng.choice(options)
        room = rng.choice(rooms)
        depth = chapter(stage)
        items = draw_items(rng, pool, items_per_depth * depth)
        out.append({
            "id": f"r{i:03d}", "boss": boss, "depth": depth, "stage": stage,
            "stage_type": stype, "seed": rng.choice(seeds), "goto": room.goto,
            "room_type": room.type, "variant": room.variant, "shape": room.shape,
            "room_name": room.name, "enemies": room.enemies,
            "items": [int(it["id"]) for it in items],
            "item_names": [str(it.get("name", "")) for it in items],
        })
    return out


def generate(cat: Catalog, count: int, rng_seed: int, boss_every: int = 5,
             items_per_depth: int = 2, holdout: tuple[set, set] = (set(), set()),
             use_blocklist: bool = True) -> list[dict]:
    rng = random.Random(rng_seed)
    held_rooms, held_seeds = holdout
    pool = cat.item_pool(use_blocklist)
    rooms: dict[tuple[int, bool], list[RoomEntry]] = {}
    seeds: dict[int, list[str]] = {}
    for depth, stage in DEPTH_STAGE.items():
        seeds[depth] = [s for s in cat.seeds(depth) if s not in held_seeds]
        for boss in (False, True):
            rooms[depth, boss] = [r for r in cat.rooms(depth, boss)
                                  if (stage, 0, r.goto) not in held_rooms]
    out = []
    for i in range(1, count + 1):
        boss = boss_every > 0 and i % boss_every == 0
        depths = [d for d in DEPTH_STAGE if rooms[d, boss] and seeds[d]]
        if not depths:
            kind = "boss" if boss else "normal"
            raise ValueError(f"no {kind} rooms or seeds left in the catalog")
        depth = rng.choice(depths)
        room = rng.choice(rooms[depth, boss])
        items = draw_items(rng, pool, items_per_depth * depth)
        out.append({
            "id": f"r{i:03d}", "boss": boss, "depth": depth, "stage": DEPTH_STAGE[depth],
            "seed": rng.choice(seeds[depth]), "goto": room.goto,
            "room_type": room.type, "variant": room.variant, "shape": room.shape,
            "room_name": room.name, "enemies": room.enemies,
            "items": [int(it["id"]) for it in items],
            "item_names": [str(it.get("name", "")) for it in items],
        })
    return out


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)      # JSON string escapes are valid TOML
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    raise TypeError(type(v))


def write_suite(path: Path, name: str, purpose: str, rng_seed: int, challenges: list[dict],
                catalog_path: str) -> None:
    head = [
        f"# Room eval suite, made by `python -m eval.room_suite` on {time.strftime('%Y-%m-%d')}",
        f"# from {catalog_path} with --rng {rng_seed}. Each challenge: restart on `seed`,",
        "# `stage <stage>`, `giveitem` each item, `goto <goto>`, then clear the room.",
        "# Bot: python -m eval.run_rooms --suite <this file>   You: add --human",
        f"name = {_toml_value(name)}",
        'kind = "rooms"',
        f"purpose = {_toml_value(purpose)}    # eval: baseline/eval only; train: for human demos",
        "character = 0          # `restart 0` = Isaac",
        f"room_steps = {ROOM_STEPS}      # decision steps (15/s) for a normal room",
        f"boss_steps = {BOSS_STEPS}      # for a boss room",
        f"enter_steps = {ENTER_STEPS}      # for the setup (restart, seed, stage, items, goto)",
        "",
    ]
    body = []
    for c in challenges:
        body.append("[[challenge]]")
        for k, v in c.items():
            body.append(f"{k} = {_toml_value(v)}")
        body.append("")
    path.write_text("\n".join(head + body), encoding="utf-8")


def _rel(path: str) -> str:
    try:
        return Path(path).resolve().relative_to(Path.cwd()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Generate a room-eval suite from the catalog")
    p.add_argument("--name", default="rooms")
    p.add_argument("--count", type=int, default=50)
    p.add_argument("--rng", type=int, default=0, help="generator seed (same seed -> same suite)")
    p.add_argument("--purpose", choices=("eval", "train"), default="eval")
    p.add_argument("--boss-every", type=int, default=5)
    p.add_argument("--items-per-depth", type=int, default=2)
    p.add_argument("--holdout", nargs="*", default=[],
                   help="suites whose rooms and seeds must not be reused")
    p.add_argument("--allow-blocklisted", action="store_true",
                   help="also grant items the scripted agent can't use (agent/config/items.toml)")
    p.add_argument("--floors", choices=("classic", "full"), default="classic",
                   help="classic: Basement/Caves/Depths (depth 1-3); full: every catalogued "
                        "floor, spread evenly over the run's 6 chapters")
    p.add_argument("--catalog", default=str(CATALOG))
    p.add_argument("--out", help="default: eval/suites/<name>.toml")
    args = p.parse_args(argv)

    cat = Catalog.load(args.catalog)
    if not cat.levels or not cat.items:
        p.error(f"{args.catalog} is empty: run `python -m eval.catalog` with the game open first")
    print(cat.summary())
    gen = generate_full if args.floors == "full" else generate
    challenges = gen(cat, args.count, args.rng, args.boss_every, args.items_per_depth,
                     load_holdout(args.holdout), not args.allow_blocklisted)
    out = Path(args.out) if args.out else SUITES / f"{args.name}.toml"
    write_suite(out, args.name, args.purpose, args.rng, challenges, _rel(args.catalog))
    by_depth = {d: sum(c["depth"] == d for c in challenges)
                for d in sorted({c["depth"] for c in challenges})}
    print(f"wrote {len(challenges)} challenges to {out} "
          f"({sum(c['boss'] for c in challenges)} boss; by depth {by_depth})")


if __name__ == "__main__":
    main()
