"""Is one more room worth its health? (SPEC §10.1.4, TASKS S31)

Once the boss room, treasure room and shop of a floor are known, nothing forces him into the
ordinary rooms that are left. `Exploring.weigh` puts a price on going into one more:
    gain   what an ordinary room holds on average, worth what it is worth to him now: a heart is
           worth more to someone hurt, a key more to someone without one
    cost   what the fight costs on average, in the points of agent/health_value.py: more the
           fewer hearts he has and the deeper he is, less if red hearts lie about on the floor
He can't know what is in a room before he is in it, so both are averages from logged rooms
(config/rooms.toml, [explore]). The strategy asks again after each room.
"""

from __future__ import annotations

from agent import health_value
from agent.loot import Loot
from agent.shopping import value_of
from agent.world import World


class Exploring:
    def __init__(self, conf: dict, loot: Loot) -> None:
        """`conf`: the [explore] table of rooms.toml."""
        self.conf, self.loot = conf, loot
        self.model: health_value.HealthValue = loot.prices["health"]

    def weigh(self, world: World, around: int) -> tuple[float, float]:
        """(gain, cost) of one more ordinary room, in points. `around`: half hearts of red
        health known to lie on the floor."""
        return round(self.gain(world, around), 2), round(self.cost(world.stats, world.stage,
                                                                   around), 2)

    def gain(self, world: World, around: int) -> float:
        c, prices = self.conf, self.loot.prices
        purse = self.loot.shopping.purse(world, "save")
        # A heart in there is of no use if those he knows of already fill him up.
        purse["missing"] = max(0, purse["missing"] - around)

        def one(**fact) -> float:
            return max(0.0, value_of(purse, [{"price": 0, "group": 0, **fact}], prices))

        coins = purse["coins"]
        return (c["keys"] * one(what="key") + c["bombs"] * one(what="bomb")
                + c["red"] * one(what="heart", red=1, soul=0)
                + c["soul"] * one(what="heart", red=0, soul=1)
                + c["coins"] * self.model.coins(coins, coins + 1) + c["other"] + c["leads"])

    def cost(self, stats: dict, stage: int, around: int) -> float:
        table = self.conf["hurt"]
        chances = table[min(max(stage, 1), len(table)) - 1]
        out = 0.0
        for n, chance in enumerate(chances, start=1):
            if n >= health_value.total(stats):       # dead: no heart gives that back
                price = self.model.worth(health_value.total(stats), stage) + self.conf["death"]
            else:
                price = self.model.damage_cost(stats, n, stage, around)
            out += chance * price
        return out
