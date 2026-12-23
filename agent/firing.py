"""Where APPROACH shoots from: lined up with an enemy, in tear range, and no closer than needed.

It used to walk right up to the nearest enemy. Over 128 logged runs that got him shot from 1-3
tiles, half of it by Horfs, which only fire within about 190 units while tears reach 260
(docs/spikes.md "Approach mode"). An enemy he can't walk to (a wall creep, one across a pit)
gave no route at all and so a random walk; it can still have a firing spot.
"""

from __future__ import annotations

import math

import numpy as np

from agent.astar import INF
from agent.baseline_combat import _axis_tol, _clear_line
from agent.dodge import HARMLESS
from agent.world import Body, Enemy, World
from bridge import schema as S

STANDOFF = 5.25          # tiles: outside a Horf's range (190 units) with some room
CLOSE_COST = 2.0         # tiles of extra walk that one tile more distance is worth
KEEP = 2.0               # score a new spot must gain to leave the current one
MIN_DIST = 1.5           # tiles
RANGE_USED = 0.92        # of the range stat
DEFAULT_RANGE = 260.0


def tear_reach(world: World) -> float:
    return RANGE_USED * float(world.stats.get("range") or DEFAULT_RANGE)


def firing_spot(world: World, field: np.ndarray, targets: list[Enemy], standoff: float = STANDOFF,
                keep: tuple[float, float] | None = None) -> tuple[Enemy, float, float] | None:
    """(target, x, y) of the best spot, or None. `field`: walking cost from the player."""
    grid, fly = world.grid, bool(world.stats.get("can_fly"))
    far = tear_reach(world) / S.TILE
    # Room to keep from the others too: rooms often hold several Horfs.
    others = [(e.x, e.y) for e in world.threats if e.type not in HARMLESS]
    best, best_score = None, math.inf
    for e in targets:
        for ux, uy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for k in np.arange(MIN_DIST, far + 0.01, 0.5):
                x, y = e.x + ux * k * S.TILE, e.y + uy * k * S.TILE
                c, r = grid.tile_of(x, y)
                if not grid.walkable(c, r, fly) or grid.spikes[r, c] or field[r, c] >= INF:
                    continue
                near = min((math.dist((x, y), o) for o in others), default=k * S.TILE) / S.TILE
                score = field[r, c] + CLOSE_COST * max(0.0, standoff - min(k, near))
                if keep is not None and math.dist(keep, (x, y)) < 0.75 * S.TILE:
                    score -= KEEP
                if score < best_score and _clear_line(grid, x, y, e.x, e.y):
                    best, best_score = (e, x, y), score
    return best


def aimed_shot(world: World, targets: list[Enemy]) -> int:
    """The shot that hits the nearest target lined up now, with a clear line in range; else 0."""
    p: Body = world.player
    for e in sorted(targets, key=lambda e: p.dist(e.x, e.y)):
        dx, dy = e.x - p.x, e.y - p.y
        if math.hypot(dx, dy) > tear_reach(world) + e.r:
            break
        lined_up = min(abs(dx), abs(dy)) <= _axis_tol(e) - 4
        if lined_up and _clear_line(world.grid, p.x, p.y, e.x, e.y):
            if abs(dx) > abs(dy):
                return S.SHOOT.index("E" if dx > 0 else "W")
            return S.SHOOT.index("S" if dy > 0 else "N")
    return 0
