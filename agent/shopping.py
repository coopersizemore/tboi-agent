"""Everything with a price: what it is worth, what paying costs, and which of it to take
(SPEC §10.1.4, TASKS S6).

`Shopping` turns the priced pickups of a room into plain facts (`offers`) and his resources
into a `purse`; `best_buys` finds the set worth most from those alone, so a chooser can use it
on a logged menu. Numbers and the user's limits: config/shop.toml. A price is in coins, or a
negative code (PickupPrice) paid with health. What health
is worth, and the limits on paying with it, are agent/health_value.py's.

Also here: what is worth a bomb in a shop (`keepers`, `donation_machines`).
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable
from dataclasses import replace
from itertools import combinations
from pathlib import Path

from agent import health_value
from agent.astar import INF
from agent.bombing import tinted_rocks
from agent.item_values import ItemValues, gain, limits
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

# PickupPrice -> (heart containers, soul hearts). Left out, so never paid: -6 the soul.
HEALTH_PRICES = {-1: (1, 0), -2: (2, 0), -3: (0, 3), -4: (1, 2), -7: (0, 1), -8: (0, 2),
                 -9: (1, 1), -1000: (0, 0)}
# Spikes under the item: a hit, not a price taken. -5 is PRICE_SPIKES; -10 isn't in the enum, and
# arrives as spike damage (docs/spikes.md).
SPIKE_PRICES = frozenset({-5, -10})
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
        if pk.sub == 0 or pk.var not in KINDS or pk.price < 0 and not payable(pk.price):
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
        """Would he pay for a good item rerolled from this one, at the usual price?"""
        c = self.conf["reroll"]
        good = {**offer, "value": self.conf["first"]["item_from"]}
        return any(best_buys(purse, [{**good, "price": p}], self.conf)[0]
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
                if (o["value"] >= c["item_from"] and item_gain(s, o, self.conf) > 0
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
    """shop.toml, with the model of what health is worth under "health", and when an item is
    worth taking (item_values.toml) under "limits"."""
    with open(path, "rb") as f:
        return {**tomllib.load(f), "health": health_value.default(), "limits": limits()}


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
    if offer["price"] in SPIKE_PRICES:
        return {"spikes": 1}
    containers, soul = HEALTH_PRICES[offer["price"]]
    return {k: n for k, n in (("containers", containers), ("soul_hearts", soul)) if n}


def payable(price: int) -> bool:
    """Is this a price he knows how to pay (in coins, or one of the known health prices)?"""
    return price > 0 or price in HEALTH_PRICES or price in SPIKE_PRICES


def _pay(s: dict, offers: list[dict], conf: dict) -> dict | None:
    """What he has left after paying for all of these; None if he can't."""
    coins = s["coins"] - sum(o["price"] for o in offers if o["price"] > 0)
    paid = [HEALTH_PRICES[o["price"]] for o in offers if o["price"] in HEALTH_PRICES]
    containers, soul_hearts = sum(p[0] for p in paid), sum(p[1] for p in paid)
    top, soul = s["max_hearts"] - 2 * containers, s["soul"] - 2 * soul_hearts
    if coins < 0 or top < 0 or soul < 0:
        return None
    red = min(s["hearts"], top + 2 * s["bone"])      # a container goes with what was in it
    left = {"max_hearts": top, "soul": soul, "hearts": red, "bone": s["bone"]}
    spikes = sum(o["price"] in SPIKE_PRICES for o in offers)
    left = health_value.damage(left, spikes * conf["health"].conf["spikes"]["price"])
    return {**left, "coins": coins, "health": health_value.total(left)}


def after_paying(s: dict, offer: dict, conf: dict) -> dict | None:
    """His health and coins once he has bought it; None if he can't pay."""
    return _pay({"bone": 0, **s}, [offer], conf)


def allowed(s: dict, offers: list[dict], conf: dict) -> bool:
    """Can he pay for all of these, and may he? Whether it is worth it is `best_buys`'."""
    left = _pay(s, offers, conf)
    if left is None:
        return False
    deals = [o.get("value", 0) for o in offers
             if o["price"] in SPIKE_PRICES or o["price"] < 0 and any(cost(o).values())]
    return not deals or conf["health"].keeps(s, left, min(deals))


def item_gain(s: dict, o: dict, conf: dict) -> float:
    """What the item on offer brings him, less the active he would drop for it."""
    return gain(o["value"], conf["limits"], s["held_value"], o["active"], o["once"])


def _value(s: dict, offers: list[dict], conf: dict) -> tuple[float, float] | None:
    """(what comes first, points gained) of buying all of these. None: not possible."""
    if not allowed(s, offers, conf):
        return None
    single = [o["group"] for o in offers if o["group"]]
    single += [ONE_SLOT[o["what"]] for o in offers if o["what"] in ONE_SLOT]
    single += ["active" for o in offers if o.get("active")]
    if len(single) != len(set(single)):
        return None                                  # one takes the other's place
    p, first, left = conf["points"], conf["first"], _pay(s, offers, conf)
    model = conf["health"]
    items = [o for o in offers if o["what"] == "item"]
    hearts = [o for o in offers if "red" in o]
    missing = min(s["missing"], left["max_hearts"] + 2 * s["bone"] - left["hearts"])
    red = max(0, min(missing, sum(o["red"] for o in hearts)))
    soul = min(s["room"], sum(o["soul"] for o in hearts))
    after = {**left, "hearts": left["hearts"] + red, "soul": left["soul"] + soul}
    points = -model.cost(s, after, s["stage"])
    points += sum(item_gain(s, o, conf) for o in items)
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
    points -= model.coins(left["coins"], s["coins"])
    if s.get("saving"):                              # the price of the item he is saving for
        points -= model.saving(left["coins"], s["coins"], s["saving"])
    if s["health"] <= first["low"]:                  # hearts, until he is above it
        due = max(0, min(red + soul, first["low"] + 1 - s["health"]))
    else:
        # The best item first, whatever else the money would buy (the user's rule).
        due = max((item_gain(s, o, conf) for o in items
                   if o["value"] >= first["item_from"]), default=0)
    return float(due), points


def value_of(s: dict, facts: list[dict], conf: dict) -> float:
    """Points gained by having all of these for free."""
    got = _value(s, facts, conf) if facts else None
    return got[1] if got else 0.0


def saving(s: dict, offers: list[dict], conf: dict) -> int:
    """The price of a good item here that he can't quite pay yet, with more coins to come;
    0 if there is none."""
    if s["phase"] != "save" or s["health"] <= conf["first"]["low"]:
        return 0
    return min((o["price"] for o in offers
                if o["what"] == "item" and o["value"] >= conf["first"]["item_from"]
                and item_gain(s, o, conf) > 0
                and s["coins"] < o["price"] <= s["coins"] + conf["points"]["save_within"]),
               default=0)


def _each_pays(s: dict, offers: list[dict], points: float, conf: dict) -> bool:
    """Is every one of these worth its price beside the others? A bad deal mustn't come in on
    the back of a good buy. What costs health must beat its price by the model's margin."""
    for i in range(len(offers)):
        rest = offers[:i] + offers[i + 1:]
        without = value_of(s, rest, conf)
        margin = conf["health"].margin if offers[i]["price"] < 0 else 0
        if points - without <= 0 or points - without < margin:
            return False
    return True


def best_buys(s: dict, offers: list[dict], conf: dict) -> tuple[list[int], float]:
    """(numbers of the offers to buy, the one to buy first in front; points gained). Tries
    every set."""
    # Logs from before a key was added lack it.
    s = {"bone": 0, **s}
    s["saving"] = saving(s, offers, conf)
    # Alone it must be allowed: then no larger set makes it so.
    ids = [i for i, o in enumerate(offers) if allowed(s, [o], conf)]
    best, score = (), (0.0, 0.0)
    for n in range(1, len(ids) + 1):
        for some in combinations(ids, n):
            chosen = [offers[i] for i in some]
            got = _value(s, chosen, conf)
            if got is not None and got > score and _each_pays(s, chosen, got[1], conf):
                best, score = some, got
    first = sorted(best, key=lambda i: _value(s, [offers[i]], conf) or (0, 0), reverse=True)
    return first, round(score[1], 2)
