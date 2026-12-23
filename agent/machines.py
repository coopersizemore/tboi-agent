"""Machines and beggars: which to give what, and how much (SPEC §10.1.4, TASKS S14).

`Machines.plays` lists the ones in a room worth playing now; `wrecks` those worth a spare bomb.
The donation machine is agent/shopping.py's. The rules are the user's, the numbers are in
config/rooms.toml. Left alone: slot machine, shell game, hell game, rotten beggar, and the crane
game, whose prize the mod can't see.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from agent.shopping import _swap
from agent.use_items import health
from agent.world import PICKUP_COLLECTIBLE, ROOM_SHOP, World, bombs_held, keys_held

BLOOD, FORTUNE, BEGGAR, DEVIL_BEGGAR, KEY_MASTER = 2, 3, 4, 5, 7
BOMB_BUM, RESTOCK, BATTERY_BUM, CONFESSIONAL = 9, 10, 13, 17
RED = frozenset({BLOOD, DEVIL_BEGGAR, CONFESSIONAL})


@dataclass(frozen=True)
class Play:
    var: int
    tile: tuple[int, int]
    what: str                   # coins | hearts | keys | bombs
    spend: int                  # at most, this time
    each: int = 1               # at a time
    why: str = ""


def held(s: dict, what: str) -> int:
    """What he has of it. Red hearts only: that is what machines take."""
    if what == "keys":
        return keys_held(s)
    return bombs_held(s) if what == "bombs" else int(s.get(what, 0))


class Machines:
    def __init__(self, shopping, conf: dict) -> None:
        self.shopping, self.conf = shopping, conf

    def plays(self, view: World, world: World, phase: str, around: int,
              given: Mapping[tuple[int, int], int] | None = None) -> list[Play]:
        """`view`: the room; `world`: him, now; `around`: half hearts of red health lying on the
        floor; `given`: tile -> what it has had from him already."""
        s, out, given = world.stats, [], given or {}
        kept = 0 if world.stage >= self.conf["machines"]["deep"] else self.conf["machines"][
            "coins_kept"]
        coins, batch = int(s.get("coins", 0)), self.conf["machines"]["batch"]
        for m in view.raw.get("slots", []):
            var, tile = m.get("var"), view.grid.tile_of(m["x"], m["y"])
            if not view.grid.inside(*tile):
                continue
            spare, why = coins - kept, ""
            if var in RED:
                n, each, why = self._red(var, world, around, given.get(tile, 0))
                if n >= each:
                    out.append(Play(var, tile, "hearts", n, each, why))
                continue
            if var in (KEY_MASTER, BOMB_BUM):        # a golden one buys an item, and is gone
                golden = "golden_key" if var == KEY_MASTER else "golden_bomb"
                if s.get(golden) and phase == "leave":
                    out.append(Play(var, tile, "keys" if var == KEY_MASTER else "bombs", 1,
                                    why="golden"))
                continue
            if var == BEGGAR or var == BATTERY_BUM and _uncharged(s):
                ok = spare >= (1 if tile in given else self.conf["beggar"]["first"])
            elif var == FORTUNE:
                f = self.conf["fortune"]
                if health(s) <= f["low"]:
                    ok, spare, why = coins > 0, coins, "hurt"
                else:
                    ok = coins >= f["coins"] or not kept and spare > 0 or tile in given
            elif var == RESTOCK:
                ok, why = spare >= self.conf["restock"]["first"] and self._poor(view, world), "poor"
            else:
                continue
            if ok and spare > 0:
                out.append(Play(var, tile, "coins", min(spare, batch), why=why or "coins"))
        return out

    def _red(self, var: int, world: World, around: int, given: int) -> tuple[int, int, str]:
        """(half hearts to give, how many at a time, why)."""
        c, s = self.conf["blood"], world.stats
        each = c["cost_deep"] if world.stage >= self.conf["machines"]["deep"] else c["cost"]
        red, now = int(s.get("hearts", 0)), health(s)
        able = min(red - 1, now - c["left"])
        # Hearts lying around that he has no room for would go to waste.
        waste = around - max(0, int(s.get("max_hearts", 0)) + 2 * int(s.get("bone", 0)) - red)
        if var == DEVIL_BEGGAR and given < c["first"] and min(able, waste) < c["first"] - given:
            return 0, each, ""                       # it wouldn't pay out
        n, why = min(able, waste), "to spare"
        if var == BLOOD and n < each and now >= c["rich"]:
            short = self.short(world)
            if 0 < short <= c["short"]:
                n, why = min(able, math.ceil(short / c["coins_each"] / each) * each), "to buy"
        return max(0, n) // each * each, each, why

    def short(self, world: World) -> int:
        """Coins missing for a good item seen in a shop; 0 if there is none or he can pay."""
        s, shop = world.stats, self.shopping
        active = int(s.get("active", 0))
        me = {"held_value": shop.values.worth(active, s) if active in shop.policy.actives else None}
        missing = [o["price"] - int(s.get("coins", 0))
                   for m in world.floor.rooms.values() if m.type == ROOM_SHOP and m.view is not None
                   for _, o in shop.offers(m.view.pickups, s)
                   if o["what"] == "item" and o["price"] > 0 and _swap(me, o) > 0
                   and o["value"] >= shop.conf["first"]["item_from"]]
        return max(0, min(missing, default=0))

    def _poor(self, view: World, world: World) -> bool:
        """Only items he doesn't want here? (Shops: rerolling there needs money he should spend.)"""
        shop, s = self.shopping, world.stats
        items = [pk for pk in view.pickups if pk.var == PICKUP_COLLECTIBLE and pk.sub > 0]
        return (bool(items) and view.room_type != ROOM_SHOP and all(
            pk.price == 0 and pk.sub not in shop.policy.quest and (
                pk.sub in shop.policy.blocklist
                or shop.values.worth(pk.sub, s) < shop.values.limits["reroll_below"])
            for pk in items))

    def wrecks(self, view: World) -> list[tuple[int, tuple[int, int]]]:
        """[(variant, tile)] of the machines and beggars a spare bomb is well spent on."""
        return [(m["var"], view.grid.tile_of(m["x"], m["y"])) for m in view.raw.get("slots", [])
                if m.get("var") in self.conf["machines"]["wreck"]]


def _uncharged(s: dict) -> bool:
    return int(s.get("active", 0)) > 0 and int(s.get("active_charge", 0)) < int(
        s.get("active_max", 0))

