"""The menus for items and for what has a price: what he could take, buy, reroll or spin down in a
cleared room, put to the chooser (SPEC §10, TASKS S41).

Only what could be done and what is known about it. Which to pick is the chooser's
(agent/strategy/rules.py), carrying it out the room controller's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from agent.item_values import ItemValues
from agent.rooms import Rooms
from agent.shopping import Shopping, allowed, payable, value_of
from agent.shopping import cost as price_of
from agent.spindown import CAR_BATTERY, gains, result
from agent.strategy.options import Decider, Decision, Option
from agent.use_items import ItemUser, health
from agent.world import (
    COLLECTIBLE_NULL,
    HIDDEN,
    PICKUP_COLLECTIBLE,
    ROOM_LIBRARY,
    Pickup,
    World,
)

if TYPE_CHECKING:
    from agent.room_controller import ItemPolicy


class ItemMenus:
    """`use`, `shopping` and `rooms` are None without abilities. `touched`, in what follows: the
    items he has had this run."""

    def __init__(self, policy: ItemPolicy, values: ItemValues, decider: Decider,
                 use: ItemUser | None, shopping: Shopping | None, rooms: Rooms | None) -> None:
        self.policy, self.values, self.decider = policy, values, decider
        self.use, self.shopping, self.rooms = use, shopping, rooms

    def spin(self, world: World, step: int, phase: str, touched: set[int]) -> tuple | None:
        """What Spindown Dice would do here: (button and held, {tile: facts}, total gain), over
        all pedestals, priced ones too. None without it, or with a quest item about."""
        use, policy, s = self.use, self.policy, world.stats
        if use is None or not world.room_clear or (spinner := use.spinner(world, step)) is None:
            return None
        items = [pk for pk in world.pickups
                 if pk.var == PICKUP_COLLECTIBLE and pk.sub != COLLECTIBLE_NULL]
        if not items or any(pk.sub in policy.quest for pk in items):
            return None
        steps = 2 if CAR_BATTERY in touched else 1
        held = int(s.get("active", 0))
        held_value = self.values.worth(held, s)
        purse, conf = self.shopping.purse(world, phase), self.shopping.conf

        def value(item: int) -> int:
            return 0 if item == 0 or item in policy.blocklist else self.values.worth(item, s)

        facts = []
        for pk in items:
            # What a "?" becomes is as unknown as what it is.
            to = HIDDEN if pk.sub == HIDDEN else result(pk.sub, policy.spindown_ids, steps)
            f = {"spins_to": None if to == HIDDEN else to, "group": pk.group, "cost": 0}
            for key, item in (("", pk.sub), ("spun_", to)):
                f[key + "value"] = value(item)
                f[key + "active"] = item in policy.actives
                f[key + "once"] = use.once(world, item)
                if pk.price != 0:                        # the price stays [VERIFY]
                    offer = {"price": pk.price, "value": value(item), "what": "item"}
                    f[key + "can"] = payable(pk.price) and allowed(purse, [offer], conf)
                    f["cost"] = f["cost"] or f[key + "can"] and -value_of(purse, [
                        {**offer, "value": 0, "group": 0, "active": False, "once": False}], conf)
            facts.append(f)
        each, total = gains(facts, held_value, self.values.limits)
        tiles = {world.grid.tile_of(pk.x, pk.y):
                 {"item": pk.sub, "spins_to": f["spins_to"], "spun_value": f["spun_value"],
                  "gain": g} for pk, f, g in zip(items, facts, each, strict=True)}
        return spinner, tiles, total

    def pedestals(self, world: World, step: int, touched: set[int], spin: tuple | None = None,
                  ) -> tuple[dict[tuple[int, int], Option], tuple[str, tuple] | None]:
        """What to do about the free items in a cleared room: the tiles to take from, and what
        to reroll (or spin down) the rest with once those are taken. Each pedestal is its own
        decision, with all of them in view."""
        s, grid, policy = world.stats, world.grid, self.policy
        items = [pk for pk in world.pickups if pk.var == PICKUP_COLLECTIBLE
                 and pk.sub != COLLECTIBLE_NULL and pk.price == 0]
        if not items or not world.room_clear:
            return {}, None
        reroller = self.use.reroller(world, step) if self.use is not None else None
        held = int(s.get("active", 0))
        if (reroller is not None and reroller[1][0] in self.use.rules.no_actives
                and any(pk.sub == HIDDEN or pk.sub in policy.actives for pk in items)):
            reroller = None                      # Void would swallow an active as well
        # None: not for him to know (HIDDEN).
        seen = {grid.tile_of(pk.x, pk.y): {
            "item": pk.sub if pk.sub != HIDDEN else None,
            "quality": policy.quality.get(pk.sub, 0) if pk.sub != HIDDEN else None,
            "value": 0 if pk.sub in policy.blocklist else self.values.worth(pk.sub, s),
            "active": pk.sub in policy.actives if pk.sub != HIDDEN else None,
            "quest": pk.sub in policy.quest,
            "once": self.use is not None and self.use.once(world, pk.sub),
            "wanted": policy.wants(pk, s), "group": pk.group} for pk in items}
        for pk, item in zip(items, seen.values(), strict=True) if len(seen) == len(items) else ():
            if item["active"] and (pk.touched or pk.sub in touched):
                item["old"] = True                   # he held it before
        if world.room_type == ROOM_LIBRARY and self.rooms is not None:
            c, had = self.rooms.conf["library"], touched | {held}
            books = frozenset(c["books"])
            for item in seen.values() if len(books & had) < c["want"] else ():
                if item["item"] in books - had and not item["group"]:
                    item["book"] = True              # three different ones make him Bookworm
        state = {"room": world.room_id, "type": world.room_type, "stage": world.stage,
                 "health": health(s), "max_hearts": int(s.get("max_hearts", 0)), "held": held,
                 "held_value": self.values.worth(held, s) if held in policy.actives else None,
                 "blind": any(pk.sub == HIDDEN for pk in items),
                 "items": list(seen.values())}
        if spin is not None:
            state["spin_total"] = spin[2]
            for tile, item in seen.items():
                item |= {k: spin[1][tile][k] for k in ("spins_to", "spun_value", "gain")}
        take, reroll, spun = {}, False, False
        for n, (tile, item) in enumerate(seen.items()):
            options = []
            if item["item"] not in policy.blocklist:
                args = {k: item[k] for k in ("item", "quality", "value", "wanted")}
                if held in policy.actives and item["active"]:
                    args |= {"once": item["once"], "drops": held,
                             "drops_quality": policy.quality.get(held, 0),
                             "drops_value": state["held_value"]}
                options.append(Option("take", args))
            if reroller is not None:
                options.append(Option("reroll", {"with": reroller[1][0]}))
            if spin is not None:
                options.append(Option("spin", {"with": spin[0][1][0], "becomes": item["spins_to"],
                                               "total": spin[2]}))
            chosen, _ = self.decider.ask(
                Decision("pedestal", {**state, "item": item["item"], "this": n},
                         [*options, Option("leave")]), world.room_id, tile)
            if chosen.skill == "take":
                take[tile] = chosen
            reroll |= chosen.skill == "reroll"
            spun |= chosen.skill == "spin"
        if spun:
            return take, spin[0]
        return take, reroller if reroll else None

    def offers(self, world: World, step: int, phase: str, ignored: set[tuple[int, int, int]],
               spin: tuple | None = None) -> tuple[Pickup | None, tuple[str, tuple] | None]:
        """What to buy next of all that has a price in a cleared room, or what to reroll (or
        spin down) it with. One decision for the lot (agent/shopping.py). Only with abilities.
        `ignored`: (var, col, row) of what he couldn't get."""
        shop, priced = self.shopping, [p for p in world.pickups if p.price != 0]
        tile_of = world.grid.tile_of
        found = shop.offers([p for p in priced if (p.var, *tile_of(p.x, p.y)) not in ignored],
                            world.stats, lambda i: self.use.once(world, i))
        # A spin may make something of what he has no use for now.
        if spin is not None and not any(
                pk.var == PICKUP_COLLECTIBLE and pk.sub != COLLECTIBLE_NULL for pk in priced):
            spin = None
        if not found and spin is None:
            return None, None
        offers = [fact for _, fact in found]
        state = {"room": world.room_id, "type": world.room_type,
                 **shop.purse(world, phase), "offers": offers}
        if spin is not None:
            for pk, f in found:
                if f["what"] == "item":
                    f |= {k: spin[1][tile_of(pk.x, pk.y)][k] for k in ("spins_to", "gain")}
            state["spin_total"] = spin[2]
        options = [Option("buy", {"offer": n, "what": f["what"], "id": f["id"]}, cost=price_of(f),
                          plan=pk)
                   for n, (pk, f) in enumerate(found) if allowed(state, [f], shop.conf)]
        conf, reroller = shop.conf["reroll"], self.use.reroller(world, step)
        if (reroller is not None and phase in conf["from_phase"]
                and reroller[1][0] not in conf["not_with"]
                and any(f["what"] == "item" and shop.could_pay(state, f) for f in offers)):
            options.append(Option("reroll", {"with": reroller[1][0]}))
        if spin is not None:
            options.append(Option("spin", {"with": spin[0][1][0], "total": spin[2]}))
        chosen, _ = self.decider.ask(Decision("offer", state, [*options, Option("leave")]))
        if chosen.skill == "spin":
            return None, spin[0]
        if chosen.skill == "reroll":
            return None, reroller
        return (chosen.plan if chosen.skill == "buy" else None), None
