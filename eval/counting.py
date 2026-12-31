"""What counts as a won run, and as one boss fight, when results and logs are read.

A module of its own, with no imports of the other eval code: the queue runner imports from the
main checkout while it runs, and this way a newer reader never needs a newer copy of a module
the runner already holds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.world import ROOM_BOSS

# The Chest and the Dark Room: the big chest there appears only after ??? or The Lamb.
FINAL_STAGE = 11


def beat_final_boss(r: dict) -> bool:
    """Whether the run of a results row killed its final boss.

    `won` is the game's own ending. A big chest that ignored him on the last stage is one too
    (C39). After Isaac or Satan it isn't counted: with the photo that chest leads on, and the
    rows don't say what he held.
    """
    return bool(r.get("won")) or (r.get("outcome") == "chest_unopened"
                                  and int(r.get("stage_reached", 0)) >= FINAL_STAGE)


def succeeded(r: dict) -> bool:
    """A success of a results row: the suite's goal reached, or the game beaten."""
    return r.get("outcome") == "success" or beat_final_boss(r)


@dataclass
class BossFight:
    """One boss room's fight, however many times he went in."""
    stage: int
    room: int
    boss: str
    hp_in: float                 # on going in the first time
    won: bool
    visits: list[int]            # indices into the run's visits


def boss_fights(visits: list[Any]) -> list[BossFight]:
    """The boss fights of one run's `run_report.Visit`s, in the order he first went in."""
    by: dict[tuple[int, int], list[int]] = {}
    for i, v in enumerate(visits):
        if v.type == ROOM_BOSS:
            by.setdefault((v.stage, v.room), []).append(i)
    fights = []
    for (stage, room), ids in by.items():
        fought = [i for i in ids if visits[i].boss]
        if not fought:
            continue
        main = max((visits[i] for i in fought), key=lambda v: v.boss_hp)
        fights.append(BossFight(stage, room, main.boss, visits[fought[0]].hp_in,
                                any(visits[i].clear_out for i in ids), ids))
    return fights
