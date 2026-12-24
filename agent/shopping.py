"""Everything with a price: what it is worth, what paying costs, and which of it to take
(SPEC §10.1.4, TASKS S6).

`Shopping` turns the priced pickups of a room into plain facts (`offers`) and his resources
into a `purse`; `best_buys` finds the set worth most from those alone, so a chooser can use it
on a logged menu. Numbers and the user's limits: config/shop.toml. A price is in coins, or a
negative code (PickupPrice) paid with health.

Also here: what is worth a bomb in a shop (`keepers`, `donation_machines`).
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable
from dataclasses import replace
from itertools import combinations
from pathlib import Path

from agent.astar import INF
from agent.bombing import tinted_rocks
from agent.item_values import ItemValues
from agent.secrets import candidates
from agent.use_items import health, heart_room, red_missing
from agent.world import (
    GRID_TRAPDOOR,
    HIDDEN,
    PICKUP_BOMB,
    PICKUP_COLLECTIBLE,
    PICKUP_HEART,
    PICKUP_KEY,
    PICKUP_LIL_BATTERY,
    PICKUP_PILL,
    PICKUP_TAROTCARD,
    PICKUP_TRINKET,
    ROOM_ANGEL,
    ROOM_DEVIL,
    ROOM_PLANETARIUM,
    ROOM_SHOP,
    ROOM_TREASURE,
    Pickup,
    World,
    bombs_held,
    keys_held,
)

CONFIG = Path(__file__).parent / "config" / "shop.toml"
OFFER_ROOMS = frozenset({ROOM_SHOP, ROOM_DEVIL, ROOM_ANGEL})
GRAB_BAG = 69
ENTITY_SHOPKEEPER = 17
SLOT_DONATION = 8
LAST_TREASURE = 6             # the last stage with treasure rooms
MAX_OFFERS = 8                # sets are tried one by one: 256 at most
SECRET_LIKELY = 3             # known rooms touching a cell that make a secret room likely

# PickupPrice -> (heart containers, soul hearts). -10 isn't in the enum: in a logged deal it
# took one soul heart, twice (docs/spikes.md). Left out, so never paid: -5 spikes, -6 the soul.
HEALTH_PRICES = {-1: (1, 0), -2: (2, 0), -3: (0, 3), -4: (1, 2), -7: (0, 1), -8: (0, 2),
                 -9: (1, 1), -10: (0, 1), -1000: (0, 0)}
# HeartSubType -> (red, soul) half hearts it gives. Others: a flat value.
HEARTS = {1: (2, 0), 2: (1, 0), 5: (4, 0), 9: (2, 0), 3: (0, 2), 6: (0, 2), 8: (0, 1),
          10: (2, 0)}
KINDS = {PICKUP_COLLECTIBLE: "item", PICKUP_HEART: "heart", PICKUP_KEY: "key",
         PICKUP_BOMB: "bomb", PICKUP_LIL_BATTERY: "battery", PICKUP_PILL: "pill",
         PICKUP_TAROTCARD: "card", PICKUP_TRINKET: "trinket", GRAB_BAG: "grab_bag"}
ONE_SLOT = {"pill": "pocket", "card": "pocket", "trinket": "trinket", "battery": "battery"}


class Shopping:
    def __init__(self, policy, values: ItemValues | None = None,
                 path: Path | str = CONFIG) -> None:
        """`policy`: the ItemPolicy, for what he never takes and what he has room for."""
        self.policy, self.values = policy, values or ItemValues.load()
        self.conf = load_config(path)
        self._needs: tuple | None = None

    def purse(self, world: World, phase: str) -> dict:
        """What the choice may depend on besides the offers."""
        s, held = world.stats, int(world.stats.get("active", 0))
        return {"stage": world.stage, "phase": phase,
                **{k: int(s.get(k, 0)) for k in ("coins", "hearts", "max_hearts", "soul", "bone")},
                "bombs": bombs_held(s), "keys": keys_held(s),
                "health": health(s), "missing": red_missing(s), "room": heart_room(s),
                "held": held,
                "held_value": self.values.worth(held, s) if held in self.policy.actives else None,
                **self.needs(world)}

    def needs(self, world: World) -> dict[str, bool]:
        """Is there something on this floor a key or a bomb would open?"""
        rooms = world.floor.rooms
        key = (world.stage, world.room_id, id(world.grid), len(rooms),
               sum(m.visited for m in rooms.values()))
        if self._needs is None or self._needs[0] != key:
            bomb = (any(m.view is not None and tinted_rocks(m.view) for m in rooms.values())
                    or any(c.touching >= SECRET_LIKELY for c in candidates(world.floor)))
            self._needs = key, {"want_key": bool(locked_treasures(world)), "want_bomb": bomb}
        return dict(self._needs[1])

    def offers(self, pickups: Iterable[Pickup], stats: dict,
               once=lambda item: False) -> list[tuple[Pickup, dict]]:
        """The priced pickups he could have a use for, each with the facts to judge it by.
        `once`: would he use this active up on the spot?"""
        out = [(pk, fact) for pk in pickups if pk.price != 0
               and (fact := self.fact(pk, stats, once)) is not None]
        if len(out) > MAX_OFFERS:
            out.sort(key=lambda o: -o[1].get("value", 5))
            out = out[:MAX_OFFERS]
        return out

    def fact(self, pk: Pickup, stats: dict, once=lambda item: False) -> dict | None:
        """What there is to know about one pickup; None if he has no use for it."""
        if pk.sub == 0 or pk.var not in KINDS or pk.price < 0 and pk.price not in HEALTH_PRICES:
            return None
        fact = {"what": KINDS[pk.var], "id": pk.sub, "price": pk.price, "group": pk.group}
        if pk.var == PICKUP_COLLECTIBLE:
            if pk.sub in self.policy.blocklist:
                return None
            hidden = pk.sub == HIDDEN
            # None: not for him to know.
            fact |= {"id": None if hidden else pk.sub,
                     "value": self.values.worth(pk.sub, stats),
                     "active": None if hidden else pk.sub in self.policy.actives,
                     "once": bool(once(pk.sub))}
        elif pk.var == PICKUP_HEART and pk.sub in HEARTS:
            fact["red"], fact["soul"] = HEARTS[pk.sub]
            if stats.get("can_soul") is False and fact["soul"]:
                return None
        elif not self.policy.wants(replace(pk, price=0), stats):
            return None                              # no free slot, a full active, a bad pill ...
        if pk.var == PICKUP_LIL_BATTERY:
            full = max(1, int(stats.get("active_max", 0)))
            fact["empty"] = round(1 - int(stats.get("active_charge", 0)) / full, 2)
        return fact

    def could_pay(self, purse: dict, offer: dict) -> bool:
        """Could he pay for a good item rerolled from this one, at the usual price?"""
        c = self.conf["reroll"]
        good = {**offer, "value": self.conf["first"]["item_from"]}
        return any(allowed(purse, [{**good, "price": p}], self.conf)
                   for p in (c["prices"] if offer["price"] > 0 else c["health_prices"]))

    def worth_a_trip(self, world: World, room: int, locked: bool, phase: str,
                     machine: bool = False) -> bool:
        """Go to this shop or deal room? Unseen ones by the user's rules, seen ones by what is
        left there. `machine`: he could bomb a donation machine there."""
        s, enter, mem = world.stats, self.conf["enter"], world.floor.rooms[room]
        if mem.visited:
            if mem.view is None or not mem.clear:
                return False
            offers = [f for _, f in self.offers(mem.view.pickups, s)]
            buys, net = best_buys(self.purse(world, phase), offers, self.conf)
            return (bool(buys) and net >= enter["trip_from"]
                    or machine and self.worth_the_machine(s, mem.view.pickups))
        if mem.type != ROOM_SHOP:
            return True
        if s.get("golden_bomb") and (not locked or s.get("golden_key")):
            return True                              # coins in there for free: keepers, the machine
        if int(s.get("coins", 0)) < enter["coins_hurt" if red_missing(s) else "coins"]:
            return False
        if not locked:
            return True
        return keys_held(s) > reserved_keys(world, phase)

    def spare_keys(self, world: World, phase: str) -> int:
        """Keys left for chests and blocks: not those for treasure rooms, nor one for a shop he
        wants to go to."""
        spare = keys_held(world.stats) - reserved_keys(world, phase)
        shop = spare > 0 and any(
            m.type == ROOM_SHOP and not m.visited and is_locked(world, r)
            and self.worth_a_trip(world, r, True, phase) for r, m in world.floor.rooms.items())
        return max(0, spare - shop)

    def worth_the_machine(self, stats: dict, pickups: Iterable[Pickup]) -> bool:
        """Would the coins from a bombed donation machine buy a heart he badly needs, or a very
        good item (the user's rule)? With a golden bomb they are free."""
        if stats.get("golden_bomb"):
            return True
        c, coins = self.conf["donation"], int(stats.get("coins", 0))
        held = int(stats.get("active", 0))
        s = {"held_value": self.values.worth(held, stats) if held in self.policy.actives else None}
        for _, o in self.offers(pickups, stats):
            short = o["price"] - coins
            if o["what"] == "item":
                if (o["value"] >= c["item_from"] and _swap(s, o) > 0
                        and 0 < short <= c["item_short"]):
                    return True
            elif (health(stats) <= c["low"] and 0 < short <= c["heart_short"]
                    and (o.get("soul") or o.get("red") and red_missing(stats))):
                return True
        return False


def keepers(world: World) -> list[tuple[int, int]]:
    """Tiles of the shopkeepers here (secret rooms have them too)."""
    return [world.grid.tile_of(n["x"], n["y"]) for n in world.raw.get("npcs", [])
            if n.get("type") == ENTITY_SHOPKEEPER]


def donation_machines(world: World) -> list[tuple[int, int]]:
    return [world.grid.tile_of(m["x"], m["y"]) for m in world.raw.get("slots", [])
            if m.get("var") == SLOT_DONATION]


def off_limits(world: World, cost):
    """The walking costs with everything for sale, every shopkeeper and trapdoors made solid."""
    cost, grid = cost.copy(), world.grid
    cost[grid.types == GRID_TRAPDOOR] = INF
    for c, r in [*keepers(world), *(grid.tile_of(p.x, p.y) for p in world.pickups if p.price)]:
        if grid.inside(c, r):
            cost[r, c] = INF
    return cost


def load_config(path: Path | str = CONFIG) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def is_locked(world: World, room: int) -> bool:
    """Do all the known doors to this room need a key?"""
    doors = [slot in m.locked for m in world.floor.rooms.values() if m.visited
             for slot, (to, _) in m.doors.items() if to == room]
    return bool(doors) and all(doors)


def reserved_keys(world: World, phase: str) -> int:
    """Keys the treasure rooms here still need. While exploring, one may not have been found yet;
    on stage 1 they are never locked (150 floors), and after Depths there are none."""
    if (phase == "save" and 1 < world.stage <= LAST_TREASURE
            and not any(m.type == ROOM_TREASURE for m in world.floor.rooms.values())):
        return 1 + len(locked_treasures(world))
    return len(locked_treasures(world))


def locked_treasures(world: World) -> list[int]:
    """Treasure rooms and planetariums still behind a lock."""
    return [r for r, m in world.floor.rooms.items()
            if m.type in (ROOM_TREASURE, ROOM_PLANETARIUM) and not m.visited
            and is_locked(world, r)]


# --------------------------------------------------------------------------- the choice

def cost(offer: dict) -> dict[str, int]:
    """What it takes, as named amounts (for the menu and the log)."""
    if offer["price"] > 0:
        return {"coins": offer["price"]}
    containers, soul = HEALTH_PRICES[offer["price"]]
    return {k: n for k, n in (("containers", containers), ("soul_hearts", soul)) if n}


def _pay(s: dict, offers: list[dict]) -> dict | None:
    """What he has left after paying for all of these; None if he can't, or mustn't."""
    coins = s["coins"] - sum(o["price"] for o in offers if o["price"] > 0)
    paid = [HEALTH_PRICES[o["price"]] for o in offers if o["price"] < 0]
    containers, soul_hearts = sum(p[0] for p in paid), sum(p[1] for p in paid)
    top, soul = s["max_hearts"] - 2 * containers, s["soul"] - 2 * soul_hearts
    if coins < 0 or top < 0 or soul < 0:
        return None
    red = min(s["hearts"], top + 2 * s["bone"])      # a container goes with what was in it
    return {"coins": coins, "max_hearts": top, "soul": soul, "hearts": red,
            "containers": containers, "health": red + soul + s["bone"]}


def _health_left(s: dict, value: int, conf: dict) -> int:
    deal = conf["deal"]
    if s["stage"] >= deal["deep"]:
        return deal["left_deep"]
    return deal["left_best"] if value >= deal["best"] else deal["left"]


def allowed(s: dict, offers: list[dict], conf: dict) -> bool:
    """Can he pay for all of these, within the limits on paying with health?"""
    left = _pay(s, offers)
    if left is None:
        return False
    deals = [o.get("value", 0) for o in offers if o["price"] < 0 and any(cost(o).values())]
    return not deals or (min(deals) >= conf["deal"]["item_from"]
                         and left["health"] >= _health_left(s, min(deals), conf)
                         and _keeps_red(s, left, min(deals), conf["deal"]))


def _keeps_red(s: dict, left: dict, value: int, deal: dict) -> bool:
    """Does a red heart stay, or is it worth going without? A deal paid in soul hearts alone
    takes none."""
    return (left["hearts"] >= min(deal["red_left"], s["hearts"])
            or left["soul"] >= deal["soul_plenty"] and value >= deal["very_good"])


def _hearts_worth(half_hearts: int, points: list[float]) -> float:
    """The worth of having this much health: the first hearts count most."""
    return sum(points[min(i // 2, len(points) - 1)] / 2 for i in range(half_hearts))


def _swap(s: dict, o: dict) -> float:
    """An active's worth, less what the one he drops for it is worth."""
    if o["active"] and s["held_value"] is not None and not o["once"]:
        return o["value"] - s["held_value"]
    return o["value"]


def _value(s: dict, offers: list[dict], conf: dict) -> tuple[float, float] | None:
    """(what comes first, points gained) of buying all of these. None: not possible."""
    if not allowed(s, offers, conf):
        return None
    single = [o["group"] for o in offers if o["group"]]
    single += [ONE_SLOT[o["what"]] for o in offers if o["what"] in ONE_SLOT]
    single += ["active" for o in offers if o.get("active")]
    if len(single) != len(set(single)):
        return None                                  # one takes the other's place
    p, first, left = conf["points"], conf["first"], _pay(s, offers)
    items = [o for o in offers if o["what"] == "item"]
    hearts = [o for o in offers if "red" in o]
    room = min(s["missing"], left["max_hearts"] + 2 * s["bone"] - left["hearts"])
    red = min(room, sum(o["red"] for o in hearts))
    soul = min(s["room"], sum(o["soul"] for o in hearts))
    after = left["health"] + red + soul
    points = _hearts_worth(after, p["hearts"]) - _hearts_worth(s["health"], p["hearts"])
    points += soul / 2 * p["soul_heart"] - left["containers"] * p["container"]
    points += sum(_swap(s, o) for o in items)
    for what, wanted in (("key", s["want_key"]), ("bomb", s["want_bomb"])):
        table, have = p[what + "s"], s[what + "s"]
        for n in range(have, have + sum(o["what"] == what for o in offers)):
            points += p[what + "_wanted"] if n == 0 and wanted else table[min(n, len(table) - 1)]
    for o in offers:
        if o["what"] == "battery":
            points += p["battery"] * o["empty"]
        elif o["what"] == "heart" and "red" not in o:
            points += p["other_heart"]
        elif o["what"] in ("pill", "card", "trinket", "grab_bag"):
            points += p[o["what"]]
    coin = p["coin_saving" if s.get("saving") else "coin"]
    points -= coin * (s["coins"] - left["coins"])
    if s["health"] <= first["low"]:                  # hearts, until he is above it
        due = min(red + soul, first["low"] + 1 - s["health"])
    else:
        # The best item first, whatever else the money would buy (the user's rule).
        due = max((_swap(s, o) for o in items if o["value"] >= first["item_from"]
                   and _swap(s, o) > 0), default=0)
    return float(due), points


def value_of(s: dict, facts: list[dict], conf: dict) -> float:
    """Points gained by having all of these for free."""
    got = _value(s, facts, conf) if facts else None
    return got[1] if got else 0.0


def saving(s: dict, offers: list[dict], conf: dict) -> bool:
    """Is there a good item here he can't quite pay yet, and more coins to come?"""
    return s["phase"] == "save" and s["health"] > conf["first"]["low"] and any(
        o["what"] == "item" and o["value"] >= conf["first"]["item_from"] and _swap(s, o) > 0
        and s["coins"] < o["price"] <= s["coins"] + conf["points"]["save_within"]
        for o in offers)


def best_buys(s: dict, offers: list[dict], conf: dict) -> tuple[list[int], float]:
    """(numbers of the offers to buy, the one to buy first in front; points gained). Tries
    every set."""
    s = {**s, "saving": saving(s, offers, conf)}
    # Alone it must be allowed: then no larger set makes it so.
    ids = [i for i, o in enumerate(offers) if allowed(s, [o], conf)]
    best, score = (), (0.0, 0.0)
    for n in range(1, len(ids) + 1):
        for some in combinations(ids, n):
            got = _value(s, [offers[i] for i in some], conf)
            if got is not None and got[1] > 0 and got > score:
                best, score = some, got
    first = sorted(best, key=lambda i: _value(s, [offers[i]], conf) or (0, 0), reverse=True)
    return first, round(score[1], 2)
