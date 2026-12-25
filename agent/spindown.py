"""Spindown Dice: what each pedestal in the room would become, and what that is worth.

Each item turns into the one with the next lower id, skipping ids with no item, hidden items
and locked ones. From External Item Descriptions' preview (`EID:getSpindownResult`, a mod that
is installed here), and not yet seen in the game [VERIFY, TASKS H15]: Dad's Note doesn't
change, a result below id 1 is nothing, and with Car Battery it goes down two.
"""

from __future__ import annotations

from collections.abc import Iterable

SPINDOWN_DICE = 723
CAR_BATTERY = 356
DADS_NOTE = 668


def result(item: int, ids: frozenset[int], steps: int = 1) -> int:
    """What `item` turns into; 0 if nothing. `ids`: the items it can turn into (those that
    exist, aren't hidden and are unlocked). `steps`: 2 with Car Battery."""
    for _ in range(steps):
        if item == DADS_NOTE:
            break
        item = next((i for i in range(item - 1, 0, -1) if i in ids), 0)
    return item


def _to_him(value: float, active: bool, once: bool, held_value: float | None,
            margin: int, take_from: int) -> float:
    """What getting this item would gain him: an active costs him the one he holds."""
    if value < take_from:
        return 0
    if active and not once and held_value is not None:
        return value - held_value if value >= held_value + margin else 0
    return value


def gains(facts: Iterable[dict], held_value: float | None,
          limits: dict[str, int]) -> tuple[list[float], float]:
    """(each pedestal's gain from a spin, the room's total). Of a choose-one group only the best
    counts, so each of its pedestals has the group's gain. What gets worse he takes first
    (or buys), so losses don't count against the total.

    A fact: value, active, once, spun_value, spun_active, spun_once, group, and `can`,
    `spun_can`: could he have it (pay for it) now, and after? `cost`: what its price is worth
    in points (0 if free): he only buys what is worth more."""
    units: dict[object, list] = {}
    keys = []
    for n, f in enumerate(facts):
        key = ("group", f["group"]) if f["group"] else ("one", n)
        keys.append(key)
        before = after = 0
        if f.get("can", True):
            before = _to_him(f["value"], f["active"], f["once"], held_value,
                             limits["swap_margin"], limits["take_from"])
        if f.get("spun_can", True):
            after = _to_him(f["spun_value"], f["spun_active"], f["spun_once"], held_value,
                            limits["swap_margin"], limits["take_from"])
        cost, best = f.get("cost", 0), units.setdefault(key, [0, 0])
        best[0], best[1] = max(best[0], before - cost), max(best[1], after - cost)
    each = {k: after - before for k, (before, after) in units.items()}
    return [each[k] for k in keys], sum(max(0, g) for g in each.values())
