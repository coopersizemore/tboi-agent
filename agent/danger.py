"""How much a fight is likely to cost, in half hearts (TASKS S2).

Counting enemies says nothing (on 1,987 logged normal rooms it did no better than chance);
which ones they are does. `config/danger.toml` holds what each kind has cost the trained
fighters, learned from the logs by tools/danger.py; kinds never seen go by their health.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent.world import World
from bridge.schema import EXPLODING_ENEMIES

CONFIG = Path(__file__).parent / "config" / "danger.toml"
HURT = 0.75       # an enemy with a share s of its health left counts s^HURT: fits the damage
                  # still to come in the middle of logged fights


@dataclass
class Danger:
    table: dict[tuple[int, int], float]     # (type, variant) -> half hearts
    scale: float
    power: float

    @classmethod
    def load(cls, path: Path | str = CONFIG) -> Danger:
        with open(path, "rb") as f:
            c = tomllib.load(f)
        return cls({tuple(map(int, k.split("."))): v for k, v in c["cost"].items()},
                   **c["from_health"])

    def value(self, type_: int, var: int, max_hp: float) -> float:
        known = self.table.get((type_, var))
        return self.scale * max(max_hp, 1.0) ** self.power if known is None else known

    def ahead(self, world: World, bosses: bool = True) -> float:
        """Half hearts the rest of this fight is likely to cost (`bosses`: theirs included)."""
        return sum(self.value(e.type, e.var, e.max_hp)
                   * min(1.0, max(e.hp, 0.0) / max(e.max_hp, 1.0)) ** HURT
                   for e in world.enemies if e.active and (bosses or not e.boss))


def blast_near(world: World, damage: float, reach: float) -> bool:
    """Would `damage` to everyone in the room blow an enemy up within `reach` of him?"""
    p = world.player
    return any((e.type, e.var) in EXPLODING_ENEMIES and e.hp <= damage
               and math.dist((e.x, e.y), (p.x, p.y)) < reach
               for e in world.enemies if e.active)
