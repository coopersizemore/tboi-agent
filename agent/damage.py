"""Damage bookkeeping (SPEC §10): which hits were the bot's fault, and whose.

Every self-inflicted hit seen in M0 carried DAMAGE_NO_PENALTIES together with
a flag naming its source (curse door, sacrifice spikes, spiked chest, IV bag).
Those are "intentional": a high-level choice, not a dodging failure. An item
whose price is spikes (-10) looks the same (SPIKES | NO_PENALTIES), wherever it
is sold. Spikes in the way never carry NO_PENALTIES (85 logged hits). A price in
heart containers is no damage at all: they are just gone (5 logged deals). Fake
damage (Dull Razor and friends) isn't a hit at all. Machine damage (blood
donation: RED_HEARTS from an ENTITY_SLOT) is counted on its own: deliberate
for a human, a navigation mistake for the bot.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

# DamageFlag bits from enums.lua.
DAMAGE_ACID = 1 << 4
DAMAGE_RED_HEARTS = 1 << 5
DAMAGE_SPIKES = 1 << 7
DAMAGE_CURSED_DOOR = 1 << 16
DAMAGE_IV_BAG = 1 << 18
DAMAGE_CHEST = 1 << 20
DAMAGE_FAKE = 1 << 21
DAMAGE_NO_PENALTIES = 1 << 28

SELF_INFLICTED = DAMAGE_CURSED_DOOR | DAMAGE_IV_BAG | DAMAGE_CHEST | DAMAGE_SPIKES
ENTITY_SLOT = 6


def classify(flags: int, room_type: int, source_type: int | None = None) -> str:
    """'fake', 'intentional', 'machine' or 'hit'. (The room's type doesn't matter: a price can
    be paid anywhere.)"""
    if flags & DAMAGE_FAKE:
        return "fake"
    if source_type == ENTITY_SLOT and flags & DAMAGE_RED_HEARTS:
        return "machine"
    if flags & DAMAGE_NO_PENALTIES and flags & SELF_INFLICTED:
        return "intentional"
    return "hit"


@dataclass
class DamageLog:
    """Counts hits by tier ('low' = combat, 'mid' = room tasks, 'human')."""

    hits: Counter = field(default_factory=Counter)
    intentional: int = 0
    machine: int = 0
    half_hearts: float = 0.0

    def record(self, msg: dict, tier: str, room_type: int) -> str:
        kind = classify(int(msg.get("flags", 0)), room_type, msg.get("source_type"))
        if kind == "hit":
            self.hits[tier] += 1
            self.half_hearts += float(msg.get("amount", 0))
        elif kind == "intentional":
            self.intentional += 1
        elif kind == "machine":
            self.machine += 1
        return kind

    @property
    def total(self) -> int:
        return sum(self.hits.values())
