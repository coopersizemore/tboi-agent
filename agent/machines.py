"""Machines and beggars: which to give what, and how much (SPEC §10.1.4, TASKS S14).

`Machines.plays` lists the ones in a room worth playing now; `wrecks` those worth a spare bomb.
The donation machine is agent/shopping.py's. The rules are the user's, the numbers are in
config/rooms.toml; what health and coins are worth is agent/health_value.py's. Left
alone: slot machine, shell game, hell game, rotten beggar, and the crane
game, whose prize the mod can't see.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from agent import health_value
from agent.shopping import item_gain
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
        self.model = shopping.conf["health"]

    def plays(self, view: World, world: World, phase: str, around: int,
              given: Mapping[tuple[int, int], int] | None = None) -> list[Play]:
        """`view`: the room; `world`: him, now; `around`: half hearts of red health lying on the
        floor; `given`: tile -> what it has had from him already."""
        s, out, given = world.stats, [], given or {}
        kept = 0 if world.stage >= self.conf["machines"]["deep"] else self.conf["machines"][
            "coins_kept"]
        coins, batch = int(s.get("coins", 0)), self.conf["machines"]["batch"]
        for m in view.machines:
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
        """(half hearts to give, how many at a time, why): as many as gain the most, after
        what they cost."""
        s, stage, model = world.stats, world.stage, self.model
        each = self.conf["blood"]["cost_deep" if stage >= self.conf["machines"]["deep"]
                                  else "cost"]
        short = self.short(world) if var == BLOOD else 0
        short = short if short <= model.conf["coins"]["save_within"] else 0
        best, most, why = 0, model.margin, ""
        for n in range(each, int(s.get("hearts", 0)) + 1, each):
            after = health_value.pay_red(s, n)
            if not model.keeps(s, after):
                break
            gain, reason = self._gain(var, world, n, given, short)
            net = gain - model.loss_cost(s, after, stage, around)
            if net >= most:
                best, most, why = n, net, reason
        return best, each, why

    def _gain(self, var: int, world: World, n: int, given: int, short: int) -> tuple[float, str]:
        """What `n` half hearts given to it get him, in points."""
        s, model = world.stats, self.model
        uses = n / self.conf["blood"]["cost_deep" if world.stage >= self.conf["machines"]["deep"]
                                      else "cost"]
        if var == DEVIL_BEGGAR:                      # nothing before the first payout
            c = self.conf["devil_beggar"]
            past = given + n - c["first"]
            if past < 0:
                return 0.0, ""
            return c["value"] * (past - max(0, given - c["first"]) + (
                c["first"] if given < c["first"] else 0)) / c["first"], "to spare"
        if var == CONFESSIONAL:
            c = self.conf["confessional"]
            soul = -model.cost(s, {**health_value.state(s), "soul": int(s.get("soul", 0)) + 2},
                               world.stage)
            return uses * (c["soul"] * soul + c["other"]), "to spare"
        coins, got = int(s.get("coins", 0)), n * self.conf["blood"]["coins_each"]
        gain = model.coins(coins, coins + got)
        if short and got >= short:                   # it gets him the item
            return gain + model.saving(coins, coins + short, coins + short), "to buy"
        return gain, "to spare"

    def short(self, world: World) -> int:
        """Coins missing for a good item seen in a shop; 0 if there is none or he can pay."""
        s, shop = world.stats, self.shopping
        active = int(s.get("active", 0))
        me = {"held_value": shop.values.worth(active, s) if active in shop.policy.actives else None}
        missing = [o["price"] - int(s.get("coins", 0))
                   for m in world.floor.rooms.values() if m.type == ROOM_SHOP and m.view is not None
                   for _, o in shop.offers(m.view.pickups, s)
                   if o["what"] == "item" and o["price"] > 0 and item_gain(me, o, shop.conf) > 0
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
        """[(variant, tile)] of the machines and beggars a spare bomb is well spent on. Not
        those wrecked already."""
        return [(m["var"], view.grid.tile_of(m["x"], m["y"])) for m in view.machines
                if m.get("var") in self.conf["machines"]["wreck"]]


def _uncharged(s: dict) -> bool:
    return int(s.get("active", 0)) > 0 and int(s.get("active_charge", 0)) < int(
        s.get("active_max", 0))

