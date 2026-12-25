"""What health is worth, and so what a trade of health costs (config/health.toml).

One model for every place where health is given or got. A state is a dict with `hearts` (red),
`max_hearts`, `soul` and `bone` in half hearts, as in the player's stats; missing keys count as
0. The price of a trade is `value(before) - value(after)`, the same for gains and losses: it
rises with the stage, and the fewer hearts he has, the dearer each one is.
"""

from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).parent / "config" / "health.toml"
KINDS = ("hearts", "max_hearts", "soul", "bone")


def state(s: dict) -> dict[str, int]:
    return {k: int(s.get(k, 0)) for k in KINDS}


def total(s: dict) -> int:
    """Half hearts of every kind."""
    return int(s.get("hearts", 0)) + int(s.get("soul", 0)) + int(s.get("bone", 0))


def damage(s: dict, n: int) -> dict[str, int]:
    """After a hit of `n` half hearts: soul hearts go first, then red."""
    out = state(s)
    for kind in ("soul", "hearts", "bone"):
        took = min(n, out[kind])
        out[kind] -= took
        n -= took
    return out


def pay_red(s: dict, n: int) -> dict[str, int]:
    """After giving `n` half hearts of red health to a machine."""
    out = state(s)
    out["hearts"] = max(0, out["hearts"] - n)
    return out


def healed(s: dict, around: int) -> dict[str, int]:
    """Once he has picked up what he can use of `around` half hearts of red health."""
    out = state(s)
    out["hearts"] += max(0, min(around, out["max_hearts"] + 2 * out["bone"] - out["hearts"]))
    return out


class HealthValue:
    def __init__(self, conf: dict) -> None:
        self.conf = conf
        self.margin = conf["margin"]

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> HealthValue:
        with open(path, "rb") as f:
            return cls(tomllib.load(f))

    # ------------------------------------------------------------------ worth

    def base(self, stage: int) -> float:
        table = self.conf["hearts"]["by_stage"]
        return table[min(max(stage, 1), len(table)) - 1]

    def worth(self, half_hearts: int, stage: int) -> float:
        """What having this much health is worth."""
        table = self.conf["hearts"]["scarcity"]
        return self.base(stage) * sum(table[min(i // 2, len(table) - 1)] / 2
                                      for i in range(half_hearts))

    def value(self, s: dict, stage: int) -> float:
        """What his health is worth: the hearts, and what is special about soul hearts and
        containers."""
        c, s = self.conf["hearts"], state(s)
        extra = c["soul"] * s["soul"] / 2 + c["container"] * s["max_hearts"] / 2
        return self.worth(total(s), stage) + self.base(stage) * extra

    def cost(self, before: dict, after: dict, stage: int) -> float:
        """The price of going from `before` to `after`; negative for a gain."""
        return self.value(before, stage) - self.value(after, stage)

    def loss_cost(self, before: dict, after: dict, stage: int, around: int = 0,
                  used: int = 0) -> float:
        """The same for health that hearts can give back: with `around` half hearts of red
        health known to lie on the floor, much of the loss doesn't last. `used`: how much of
        that he needs on the way, to survive losing more than he has."""
        now = self.cost(before, after, stage)
        if around <= 0:
            return now
        lasting = self.cost(healed(before, around), healed(after, around - used), stage)
        return lasting + self.conf["hearts"]["transient"] * (now - lasting)

    def damage_cost(self, s: dict, n: int, stage: int, around: int = 0) -> float:
        return self.loss_cost(s, damage(s, n), stage, around)

    def pays(self, gain: float, cost: float) -> bool:
        return gain - cost >= self.margin

    # ------------------------------------------------------------------ limits

    def keeps(self, before: dict, after: dict, value: float = 0) -> bool:
        """May he pay this at all? He never pays himself to death, and a red heart stays
        unless there are plenty of soul hearts and what he gets (`value`) is very good."""
        c = self.conf["limits"]
        if total(after) < c["keep"]:
            return False
        had, left = state(before), state(after)
        return (left["hearts"] >= min(c["red_left"], had["hearts"])
                or left["soul"] >= c["soul_plenty"] and value >= c["very_good"])

    # ------------------------------------------------------------------ coins

    def coins(self, have: float, to: float) -> float:
        """What the coins between holding `have` and holding `to` are worth."""
        table, out, at = self.conf["coins"]["worth"], 0.0, have
        while at < to:
            step = min(to, (at // 10 + 1) * 10)
            out += (step - at) * table[min(int(at // 10), len(table) - 1)]
            at = step
        return out

    def saving(self, have: float, to: float, target: float) -> float:
        """What the coins between `have` and `to` are worth on top while he is short of
        `target` coins, for a good item at that price."""
        c, out, at = self.conf["coins"], 0.0, have
        while at < min(to, target):
            step = min(to, target, at + 1)
            out += (step - at) * max(0.0, c["saving"] - self.coins(at, at + 1))
            at = step
        return out


@lru_cache(maxsize=1)
def default() -> HealthValue:
    return HealthValue.load()
