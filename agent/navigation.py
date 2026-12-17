"""Path following inside a room: A* to a tile, then steer with the 8 move directions."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from agent.astar import COST_SHOOTABLE, astar
from agent.world import World
from bridge import schema as S
from bridge.encode import CH

ARRIVE_DIST = 12.0          # world units from the goal tile's center
STUCK_STEPS = 45            # decision steps (3 s) without getting closer
PROGRESS_EPS = 8.0          # world units that count as progress


def direction_to_move(dx: float, dy: float) -> int:
    """Nearest of the 8 move directions (index into S.MOVE) for vector (dx, dy)."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return 0
    angle = math.atan2(dy, dx)                 # screen axes: y down
    sector = round(angle / (math.pi / 4)) % 8   # 0 = E, 2 = S, 4 = W, 6 = N
    return (3, 4, 5, 6, 7, 8, 1, 2)[sector]


def direction_to_shoot(dx: float, dy: float) -> int:
    """Shoot head index (N, E, S, W) along the dominant axis of (dx, dy)."""
    if abs(dx) >= abs(dy):
        return S.SHOOT.index("E") if dx > 0 else S.SHOOT.index("W")
    return S.SHOOT.index("S") if dy > 0 else S.SHOOT.index("N")


@dataclass
class NavResult:
    move: int
    status: str                       # moving | arrived | no_path | stuck | blocked
    blocker: tuple[int, int] | None = None


class Navigator:
    def __init__(self) -> None:
        self.goal: tuple[int, int] | None = None
        self.best = math.inf
        self.last_progress = 0
        self.path: list[tuple[int, int]] | None = None

    def reset(self) -> None:
        self.goal = None
        self.path = None

    def to_tile(self, world: World, cost: np.ndarray, goal: tuple[int, int], step: int,
                arrive: float = ARRIVE_DIST) -> NavResult:
        grid = world.grid
        p = world.player
        gx, gy = grid.center(*goal)
        dist = math.hypot(gx - p.x, gy - p.y)
        if goal != self.goal:
            self.goal, self.best, self.last_progress = goal, dist, step
        if dist <= arrive:
            return NavResult(0, "arrived")
        if dist < self.best - PROGRESS_EPS:
            self.best, self.last_progress = dist, step
        elif step - self.last_progress > STUCK_STEPS:
            self.last_progress = step   # report once, then keep trying
            return NavResult(0, "stuck")

        start = grid.tile_of(p.x, p.y)
        if start == goal:
            return NavResult(direction_to_move(gx - p.x, gy - p.y), "moving")
        path = astar(cost, start, goal)
        self.path = path
        if path is None:
            return NavResult(0, "no_path")
        nxt = path[1]
        if cost[nxt[1], nxt[0]] == COST_SHOOTABLE:   # poop, TNT or a fireplace in the way
            return NavResult(0, "blocked", nxt)
        # Look ahead to the furthest of the next 3 tiles reachable in a straight line.
        wp = nxt
        for cand in path[2:4]:
            if _straight_clear(grid, cost, (p.x, p.y), cand):
                wp = cand
            else:
                break
        wx, wy = grid.center(*wp)
        return NavResult(direction_to_move(wx - p.x, wy - p.y), "moving")


def _straight_clear(grid, cost, start: tuple[float, float], tile: tuple[int, int]) -> bool:
    """True if every tile sampled on the straight line to `tile` is plain floor."""
    tx, ty = grid.center(*tile)
    sx, sy = start
    n = max(2, int(math.hypot(tx - sx, ty - sy) / 10))
    for i in range(1, n + 1):
        x = sx + (tx - sx) * i / n
        y = sy + (ty - sy) * i / n
        c, r = grid.tile_of(x, y)
        if not grid.inside(c, r) or cost[r, c] != 1.0:
            return False
        if grid.classes[r, c, CH["spikes"]]:
            return False
    return True
