"""What a pedestal item is worth to this bot (SPEC §10.1.3, TASKS S11).

`config/item_values.toml` has a value, tags and a reason per item; `worth` adjusts the value
to the state he is in. The choice itself is `strategy.rules.ValueChooser`'s.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from agent.use_items import health, heart_room

CONFIG = Path(__file__).parent / "config" / "item_values.toml"
MAX_VALUE = 10


def gain(value: float, limits: dict[str, int], held_value: float | None = None,
         active: bool | None = False, once: bool = False, old: bool = False) -> float:
    """What getting an item worth `value` brings him; 0: leave it. The one rule for swaps: an
    active costs him the one he holds (`held_value`; None: none), and must be worth
    `swap_margin` more. Not one he uses up on the spot (`once`): he takes the old one back.
    `old`: it was his before. He gave it up for a book, and the margin is for swapping it
    away, not for getting it back (the D6 stayed behind for Book of Belial, 12-24)."""
    if value < limits["take_from"]:
        return 0
    if not active or once or held_value is None:
        return value
    return value - held_value if value >= held_value + (1 if old else limits["swap_margin"]) else 0


@dataclass
class ItemValues:
    items: dict[int, tuple[int, frozenset[str], str]]     # id -> value, tags, why
    limits: dict[str, int]
    adjust: dict[str, int]

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> ItemValues:
        with open(path, "rb") as f:
            c = tomllib.load(f)
        return cls({int(i): (v, frozenset(tags.split()), why)
                    for i, (v, tags, why) in c["items"].items()}, c["limits"], c["adjust"])

    def base(self, item: int) -> int:
        """The value in the table; an item he can't see, or a new one, counts as unknown."""
        return self.items[item][0] if item in self.items else self.limits["unknown"]

    def worth(self, item: int, stats: dict) -> int:
        value = self.base(item)
        if value <= 0 or item not in self.items:
            return value
        tags = self.items[item][1]
        if "flight" in tags and stats.get("can_fly"):
            value += self.adjust["flight_again"]
        if "health" in tags:
            if heart_room(stats) < 2:
                value += self.adjust["health_full"]
            elif health(stats) <= self.adjust["low_health"]:
                value += self.adjust["health_low"]
        return min(MAX_VALUE, max(1, value))

@lru_cache(maxsize=1)
def limits() -> dict[str, int]:
    return ItemValues.load().limits
