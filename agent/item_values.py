"""What a pedestal item is worth to this bot (SPEC §10.1.3, TASKS S11).

`config/item_values.toml` has a value, tags and a reason per item; `worth` adjusts the value
to the state he is in. The choice itself is `strategy.rules.ValueChooser`'s.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent.use_items import health, heart_room

CONFIG = Path(__file__).parent / "config" / "item_values.toml"
MAX_VALUE = 10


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
