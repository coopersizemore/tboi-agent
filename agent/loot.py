"""Chests, and pickups that a bomb or a key would let him reach (SPEC §10.1.4, TASKS S16).

`Loot.find` lists what could be done in one room (seen now, or as remembered), each with what
it is worth and what it costs:
    chest   walk into it: golden, old, eternal and mega ones take keys, red ones may hold bombs
    stone   bomb a stone chest
    reach   bomb the rocks (or shoot the barrel) that shut off some pickups
    block   open the key blocks that do
What lies on the floor in the open needs none of this: the room controller just takes it.
Numbers: config/loot.toml. A chest's variant is what a player sees on it (mimics have blood on
them), its contents are not.
"""

from __future__ import annotations

import copy
import math
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from agent import health_value
from agent.astar import INF, astar, distance_field, room_cost
from agent.bombing import (
    BREACH_COST,
    BREAK_REACH,
    BREAKABLE,
    blasts,
    bomb_spot,
    bridged,
    plan_breach,
    spiked_bridges,
    walk_field,
)
from agent.dodge import ROAMING
from agent.navigation import avoid_spikes
from agent.shopping import ONE_SLOT, Shopping, off_limits, value_of
from agent.use_items import health
from agent.world import (
    CHEST_BROWN,
    CHEST_RED,
    CHEST_STONE,
    CHEST_WOODEN,
    CHESTS,
    GRID_LOCK,
    PICKUP_COIN,
    PICKUP_COLLECTIBLE,
    UNLIMITED,
    Pickup,
    World,
    keys_held,
)
from bridge.encode import CH, GRID_TNT

CONFIG = Path(__file__).parent / "config" / "loot.toml"
FREE_CHESTS = (CHEST_BROWN, CHEST_WOODEN)
COINS = {1: 1, 2: 5, 3: 10, 4: 2, 5: 1, 7: 3}      # CoinSubType -> coins (not the sticky nickel)
# (variant, subtype) -> how many keys or bombs it counts as: double packs, golden ones
COUNT = {(30, 3): 2, (40, 2): 2, (30, 2): 3, (40, 4): 3}
MAX_SHUT = 8            # shut-off pickups per room planned for: a plan takes a few ms
MAX_LOCKS = 3           # key blocks for one group
CLOSE = 60.0            # world units: pushed about, still the same chest


@dataclass(frozen=True)
class Find:
    kind: str                           # chest | stone | reach | block
    tile: tuple[int, int]               # the chest, or the pickup to get to
    gain: float                         # points
    net: float                          # ... less what is spent
    bombs: int = 0
    keys: int = 0                       # at most
    var: int = 0                        # the chest's
    spare_keys: int = 0                 # keys to spare it takes
    stand: tuple[int, int] | None = None    # stone, block: where to bomb or push from
    lock: tuple[int, int] | None = None     # the first key block


@dataclass(frozen=True)
class Opening:
    """How to get to `tile`, and which pickups that puts within reach. Geometry only."""
    kind: str
    tile: tuple[int, int]
    opens: tuple[int, ...]              # numbers in `world.pickups`
    n: int                              # bombs or keys
    stand: tuple[int, int] | None = None
    lock: tuple[int, int] | None = None


@dataclass
class Loot:
    shopping: Shopping
    conf: dict = field(default_factory=lambda: load_config())
    _seen: dict = field(default_factory=dict, repr=False)      # room -> (what it was, openings)

    def __post_init__(self) -> None:
        self.chests = {int(k): v for k, v in self.conf["chests"].items()}
        self.locks = {int(k): v for k, v in self.conf["keys"].items()}
        # Shop prices for the rest, but keys and bombs at what spending them costs here.
        points = {**self.shopping.conf["points"], **self.conf["cost"]}
        self.prices = {**self.shopping.conf, "points": points}

    def reset(self) -> None:
        self._seen.clear()

    # ------------------------------------------------------------------ worth

    def spent(self, what: str, have: int, n: int) -> float:
        """What it costs to spend `n` of `have` keys or bombs."""
        if have >= UNLIMITED:
            return 0.0
        table = self.conf["cost"][what]
        return sum(table[min(i, len(table) - 1)] for i in range(max(have - n, 0), have))

    def chest(self, var: int, stats: dict, bombs: int, spare: int) -> float:
        """What a chest he can walk to is worth, less what opening it takes; 0: leave it."""
        gain = self.chests.get(var, 0.0)
        if var in self.locks:
            lock, have = self.locks[var], keys_held(stats)
            if spare < lock["spare"]:
                return 0.0
            return max(0.0, gain - self.spent("keys", have, min(lock["spend"], spare)))
        if var == CHEST_STONE:
            return max(0.0, gain - self.spent("bombs", bombs, 1)) if bombs > 0 else 0.0
        if var == CHEST_RED and health(stats) < self.conf["limits"]["red_health"]:
            return 0.0
        return gain

    def worth(self, world: World, pickups: list[Pickup], phase: str, bombs: int,
              spare: int, keys: int) -> float:
        """What these are worth to him, all together, with this many bombs and keys left. Only
        what he would really take counts."""
        stats, shop, limits = world.stats, self.shopping, self.shopping.values.limits
        purse = {**shop.purse(world, phase), "bombs": bombs, "keys": keys}
        total, facts, slots, coins = 0.0, [], set(), 0
        for pk in sorted(pickups, key=lambda p: -shop.values.base(p.sub)
                         if p.var == PICKUP_COLLECTIBLE else 0):       # the best item first
            if pk.var in CHESTS:
                total += self.chest(pk.var, stats, bombs, spare) if pk.sub else 0.0
                continue
            if pk.var != PICKUP_COLLECTIBLE and not shop.policy.wants(pk, stats, phase):
                continue
            if pk.var == PICKUP_COIN:
                have = int(stats.get("coins", 0)) + coins
                coins += COINS.get(pk.sub, 0)
                total += self.prices["health"].coins(have, int(stats.get("coins", 0)) + coins)
                continue
            fact = shop.fact(pk, stats)
            if fact is None:
                continue
            slot = "active" if fact.get("active") else ONE_SLOT.get(fact["what"])
            if slot in slots or pk.group and pk.group in slots:
                continue
            if fact["what"] == "item":
                swaps = fact["active"] and purse["held_value"] is not None
                least = purse["held_value"] + limits["swap_margin"] if swaps else 0
                if fact["value"] < max(least, limits["take_from"]):
                    continue
            slots |= {slot, pk.group} - {None, 0}
            facts += [fact] * COUNT.get((pk.var, pk.sub), 1)
        return total + max(0.0, value_of(purse, facts, self.prices))

    def wanted(self, f: Find, stats: dict, here: bool) -> bool:
        """Worth doing? What costs him nothing (a golden key or bomb) is worth it for any gain."""
        free = (f.keys or f.bombs) and f.net >= f.gain
        limits = self.conf["limits"]
        return f.net > 0 if free else f.net >= limits["net_from" if here else "trip_from"]

    # ------------------------------------------------------------------ the list

    def find(self, view: World, world: World, phase: str, bombs: int, spare: int) -> list[Find]:
        """`view`: the room; `world`: him, now. `spare`: keys to spare."""
        chests = any(pk.var in CHESTS and pk.sub and pk.price == 0 for pk in view.pickups)
        limits = self.conf["limits"]
        openings = self.openings(view, 0 if bombs <= 0 else limits[
            "bombs_free" if bombs >= UNLIMITED else "bombs"])
        if not chests and not openings:
            return []
        stats, keys, pickups = world.stats, keys_held(world.stats), view.pickups
        out = self._chests(view, stats, bombs, spare) if chests else []
        left = unsafe(view, stats)                  # coins behind the rocks stay where they are
        for o in openings:
            b, k = (0, o.n) if o.kind == "block" else (o.n, 0)
            if b > bombs or k > spare:
                continue
            opens = [pickups[i] for i in o.opens if not (left and pickups[i].var == PICKUP_COIN)]
            gain = self.worth(world, opens, phase, _left(bombs, b),
                              _left(spare, k), _left(keys, k))
            net = gain - self.spent("bombs", bombs, b) - self.spent("keys", keys, k)
            if gain > 0:
                out.append(Find(o.kind, o.tile, round(gain, 2), round(net, 2), b, k,
                                stand=o.stand, lock=o.lock, spare_keys=k))
        return sorted(out, key=lambda f: (-f.net, f.tile))

    def _chests(self, view: World, stats: dict, bombs: int, spare: int) -> list[Find]:
        grid = view.grid
        cost = off_limits(view, room_cost(view))
        # Fires and poop on the way are no obstacle: he shoots them. A red chest often stands
        # between four fires.
        field_ = _reach(view)
        out = []
        for pk in view.pickups:
            tile = grid.tile_of(pk.x, pk.y)
            if (pk.var not in CHESTS or pk.var in FREE_CHESTS or not pk.sub or pk.price
                    or not grid.inside(*tile)):
                continue
            net = self.chest(pk.var, stats, bombs, spare)
            if net <= 0:
                continue
            gain = self.chests[pk.var]
            if pk.var == CHEST_STONE:
                around = cost.copy()
                around[tile[1], tile[0]] = INF       # it stands there
                spot = bomb_spot(view, around, tile)
                if spot is not None:
                    out.append(Find("stone", tile, gain, round(net, 2), 1, stand=spot,
                                    var=pk.var))
            elif field_[tile[1], tile[0]] < INF:
                lock = self.locks.get(pk.var, {"spare": 0, "spend": 0})
                out.append(Find("chest", tile, gain, round(net, 2), var=pk.var,
                                keys=min(lock["spend"], spare), spare_keys=lock["spare"]))
        return out

    # ------------------------------------------------------------------ geometry

    def openings(self, view: World, bombs: int) -> list[Opening]:
        """Ways to the pickups he can't walk to, with at most this many bombs. Slow, so kept until
        something moves."""
        key = (bombs, bool(view.stats.get("can_fly")),
               tuple((p.get("var"), p.get("sub"), view.grid.tile_of(p["x"], p["y"]))
                     for p in view.raw.get("pickups", [])), len(view.fires), len(view.slots))
        old = self._seen.get(view.room_id)
        if old is None or old[0] is not view.grid or old[1] != key:
            old = self._seen[view.room_id] = view.grid, key, self._openings(view, bombs)
        return old[2]

    def _openings(self, view: World, bombs: int) -> list[Opening]:
        grid, pickups = view.grid, view.pickups
        # Where he could go already, poop on the way included: he shoots that.
        reach = _reach(view)
        shut = {}
        for i, pk in enumerate(pickups):
            c, r = grid.tile_of(pk.x, pk.y)
            if (pk.price == 0 and pk.sub != 0 and grid.inside(c, r) and reach[r, c] == INF
                    and grid.walkable(c, r, bool(view.stats.get("can_fly")))):
                shut[i] = c, r
        out, done = [], set()
        if not shut:
            return out
        # Quick look first: what no bomb or key could free is not worth planning for.
        rock = np.isin(grid.types, BREAKABLE) | (grid.types == GRID_TNT)
        pit, beside = grid.classes[..., CH["pit"]] > 0, np.zeros_like(rock)
        beside[1:] |= rock[:-1]
        beside[:-1] |= rock[1:]
        beside[:, 1:] |= rock[:, :-1]
        beside[:, :-1] |= rock[:, 1:]
        rock |= pit & beside                         # a rock may fill the gap next to it
        best = [None if not any_.any() else _reach(_without(view, _tiles(any_)))
                for any_ in (rock if bombs else rock & False, grid.types == GRID_LOCK)]
        for i, tile in list(shut.items())[:MAX_SHUT]:
            if i in done:
                continue
            c, r = tile
            ways = [_bomb_way(view, tile, bombs)
                    if best[0] is not None and best[0][r, c] < INF else None,
                    _key_way(view, tile) if best[1] is not None and best[1][r, c] < INF else None]
            for way in ways:
                if way is None:
                    continue
                after, kind, n, stand, lock = way
                field_ = _reach(after)
                opens = tuple(j for j, (x, y) in shut.items() if field_[y, x] < INF)
                out.append(Opening(kind, tile, opens, n, stand, lock))
                done |= set(opens)
        return out


def _left(have: int, n: int) -> int:
    return have if have >= UNLIMITED else have - n


def _reach(view: World) -> np.ndarray:
    p = view.player
    return distance_field(avoid_spikes(view.grid, off_limits(view, room_cost(view))),
                          view.grid.tile_of(p.x, p.y))


def _tiles(mask: np.ndarray) -> list[tuple[int, int]]:
    rows, cols = np.nonzero(mask)
    return list(zip(cols.tolist(), rows.tolist(), strict=True))


def _without(view: World, tiles) -> World:
    """The room once these tiles are gone."""
    out, g = copy.copy(view), view.grid
    types, classes = g.types.copy(), g.classes.copy()
    for c, r in tiles:
        types[r, c] = 0
        classes[r, c, [CH["rock"], CH["shootable"], CH["wall"], CH["pit"]]] = 0
    out.grid = replace(g, types=types, classes=classes)
    return out


def _bomb_way(view: World, tile: tuple[int, int], most: int):
    """(the room afterwards, "reach", bombs, None, None), or None."""
    n = 0
    for _ in range(most + 1):                        # and a barrel
        plan = plan_breach(view, off_limits(view, room_cost(view)), tile, 1)
        if plan is None:
            return None
        g = view.grid
        if plan.kind == "bomb":
            n += 1
            centers = blasts(view, g.center(*plan.stand))
        else:
            centers = blasts(view, g.center(*plan.target))
        if n > most:
            return None
        rocks = _tiles(np.isin(g.types, BREAKABLE) | (g.types == GRID_TNT))
        gone = [(c, r) for c, r in rocks
                if min(math.dist(g.center(c, r), b) for b in centers) <= BREAK_REACH]
        filled = []                                  # with spikes on it, it is no way for loot
        if plan.kind == "bomb":
            spiked = spiked_bridges(view, plan.stand)
            filled = [t for t in bridged(view, plan.stand) if t not in spiked]
        view = _without(view, gone + filled)
        if _reach(view)[tile[1], tile[0]] < INF:
            return view, "reach", n, None, None
    return None


def _key_way(view: World, tile: tuple[int, int]):
    """(the room afterwards, "block", keys, where to stand, the first block), or None."""
    g, p = view.grid, view.player
    if not (g.types == GRID_LOCK).any():
        return None
    start, cost = g.tile_of(p.x, p.y), off_limits(view, room_cost(view))
    locks = (g.types == GRID_LOCK) & (cost == INF)   # an open one stays there, passable
    through = avoid_spikes(g, cost).copy()
    through[locks] = BREACH_COST
    path = astar(through, start, tile, corners=locks) or ()
    blocks = [t for t in path if locks[t[1], t[0]]]
    if not 0 < len(blocks) <= MAX_LOCKS:
        return None
    field_, (c, r) = walk_field(view, cost, start), blocks[0]
    near = [(field_[y, x], (x, y)) for x, y in ((c - 1, r), (c + 1, r), (c, r - 1), (c, r + 1))
            if g.inside(x, y) and field_[y, x] < INF]
    if not near:
        return None
    return _without(view, blocks), "block", len(blocks), min(near)[1], blocks[0]


def unsafe(view: World, stats: dict) -> bool:
    """Is this room, as last seen, no place for coins, bombs and secret walls just now? Something
    that can't be killed roams it and he is low (config/health.toml, TASKS C34)."""
    return (health(stats) <= health_value.default().conf["roaming"]["skip_at"]
            and any(e.type in ROAMING for e in view.enemies))


def load_config(path: Path | str = CONFIG) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)
