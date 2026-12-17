"""Path following inside a room: A* to a tile, then steer with the 8 move directions."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from agent.astar import COST_SHOOTABLE, INF, astar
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
                arrive: float = ARRIVE_DIST, allow_spikes: bool = True) -> NavResult:
        """Walk to `goal`. Routes avoid spikes entirely when they can; with
        `allow_spikes` False there is no route if spikes are the only way."""
        grid = world.grid
        p = world.player
        gx, gy = grid.center(*goal)
        dist = math.hypot(gx - p.x, gy - p.y)
        if goal != self.goal:
            self.goal, self.best, self.last_progress = goal, math.inf, step
        if dist <= arrive:
            return NavResult(0, "arrived")

        start = grid.tile_of(p.x, p.y)
        path = None
        if start != goal:
            # The A* spike cost alone still let diagonal steps clip a spike's corner.
            path = astar(avoid_spikes(grid, cost), start, goal)
            if path is None and allow_spikes:
                path = astar(cost, start, goal)
            if path is None:
                self.path = None
                return NavResult(0, "no_path")
        self.path = path

        # Progress is measured along the path. Straight-line distance grows on a
        # detour (seen: a spike maze whose route first leads away from the
        # plate; "stuck" fired and the random walk stepped onto spikes).
        if path is None:
            left = dist
        else:
            nx, ny = grid.center(*path[1])
            left = (len(path) - 2) * S.TILE + math.hypot(nx - p.x, ny - p.y)
        if left < self.best - PROGRESS_EPS:
            self.best, self.last_progress = left, step
        elif step - self.last_progress > STUCK_STEPS:
            self.last_progress = step   # report once, then keep trying
            return NavResult(0, "stuck")

        if path is None:
            return NavResult(direction_to_move(gx - p.x, gy - p.y), "moving")
        nxt = path[1]
        if cost[nxt[1], nxt[0]] == COST_SHOOTABLE:   # poop, TNT or a fireplace in the way
            return NavResult(0, "blocked", nxt)
        # A fire is reported a tile early, so the player stops (and shoots it)
        # out of reach of its hitbox; it slid into a red fire stopping next to it.
        if len(path) > 2:
            far = path[2]
            if cost[far[1], far[0]] == COST_SHOOTABLE and fire_at(world, far):
                return NavResult(0, "blocked", far)
        # Look ahead to the furthest of the next 3 tiles reachable in a straight line.
        wp = nxt
        for cand in path[2:4]:
            if _straight_clear(grid, cost, (p.x, p.y), cand):
                wp = cand
            else:
                break
        wx, wy = grid.center(*wp)
        return NavResult(direction_to_move(wx - p.x, wy - p.y), "moving")


def fire_at(world: World, tile: tuple[int, int]) -> bool:
    """Is there a fireplace (an entity, not a grid tile) on `tile`?"""
    g = world.grid
    return any(g.tile_of(f.x, f.y) == tile for f in world.fires)


def avoid_spikes(grid, cost: np.ndarray) -> np.ndarray:
    """`cost` with spike tiles impassable (a copy, only if there are any)."""
    spikes = grid.classes[..., CH["spikes"]] > 0
    if not spikes.any():
        return cost
    out = cost.copy()
    out[spikes] = INF
    return out


def crosses_spikes(grid, start: tuple[float, float], end: tuple[float, float]) -> bool:
    """Does the straight walk from `start` to `end` pass over a spike tile?"""
    (sx, sy), (ex, ey) = start, end
    n = max(2, int(math.hypot(ex - sx, ey - sy) / 8))
    for i in range(n + 1):
        c, r = grid.tile_of(sx + (ex - sx) * i / n, sy + (ey - sy) * i / n)
        if grid.has(c, r, "spikes"):
            return True
    return False


HITBOX = 8.0               # world units: half-width of the corridor the player sweeps


def _straight_clear(grid, cost, start: tuple[float, float], tile: tuple[int, int]) -> bool:
    """True if the player's hitbox, moved straight to `tile`, stays on plain floor.

    Checking only the center line steered the player along a 1-tile corridor
    while its hitbox still overlapped the rock at the corner, so it caught there.
    """
    tx, ty = grid.center(*tile)
    sx, sy = start
    n = max(2, int(math.hypot(tx - sx, ty - sy) / 4))   # fine enough not to skip a tile corner
    for i in range(1, n + 1):
        x = sx + (tx - sx) * i / n
        y = sy + (ty - sy) * i / n
        for ox, oy in ((0, 0), (-HITBOX, -HITBOX), (HITBOX, -HITBOX),
                       (-HITBOX, HITBOX), (HITBOX, HITBOX)):
            c, r = grid.tile_of(x + ox, y + oy)
            if not grid.inside(c, r) or cost[r, c] != 1.0:
                return False
            if grid.classes[r, c, CH["spikes"]]:
                return False
    return True
