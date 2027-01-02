"""A* over a room's tile grid (SPEC §9).

8-connected. A diagonal step is allowed only when both orthogonal neighbors are
passable, so paths never cut a rock's corner (the player's hitbox would snag).
"""

from __future__ import annotations

import heapq
import math

import numpy as np

from agent.world import Grid, World
from bridge.encode import CH

INF = math.inf

# Per-tile cost of entering it.
COST_FLOOR = 1.0
COST_SPIKES = 25.0
COST_SHOOTABLE = 6.0     # passable for planning: the controller shoots it first (BLOCKED)
COST_NEAR_FIRE = 3.0     # tiles next to a fireplace


def cost_map(grid: Grid, can_fly: bool = False, through_shootable: bool = True) -> np.ndarray:
    """(h, w) entry cost per tile; inf = impassable."""
    c = grid.classes
    cost = np.full((grid.h, grid.w), COST_FLOOR, np.float64)
    blocked = (c[..., CH["wall"]] > 0) | (c[..., CH["rock"]] > 0) | (c[..., CH["door_closed"]] > 0)
    blocked |= grid.void
    if not can_fly:
        blocked |= c[..., CH["pit"]] > 0
    cost[grid.spikes] = COST_SPIKES
    shoot = c[..., CH["shootable"]] > 0
    cost[shoot] = COST_SHOOTABLE if through_shootable else INF
    cost[blocked] = INF
    return cost


def room_cost(world: World) -> np.ndarray:
    """cost_map plus entity obstacles: fireplaces (shootable, except those that tears don't put
    out) and machines/beggars (solid)."""
    grid = world.grid
    cost = cost_map(grid, can_fly=bool(world.stats.get("can_fly")))
    for f in world.fires:
        c, r = grid.tile_of(f.x, f.y)
        if grid.inside(c, r) and cost[r, c] < INF:
            cost[r, c] = COST_SHOOTABLE
        # Fires hurt on contact and their hitbox spills over: keep a tile away
        # when there's room (seen: walked past a red fire to reach a plate).
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                nc, nr = c + dc, r + dr
                if (dc or dr) and grid.inside(nc, nr) and cost[nr, nc] < COST_SHOOTABLE:
                    cost[nr, nc] += COST_NEAR_FIRE
    for f in world.lasting_fires:
        c, r = grid.tile_of(f.x, f.y)
        if grid.inside(c, r):
            cost[r, c] = INF
    for sl in world.slots:
        c, r = grid.tile_of(sl.x, sl.y)
        if grid.inside(c, r):
            cost[r, c] = INF
    return cost


def astar(cost: np.ndarray, start: tuple[int, int], goal: tuple[int, int],
          goal_ok_if_blocked: bool = True,
          corners: np.ndarray | None = None) -> list[tuple[int, int]] | None:
    """Path of (col, row) tiles from start to goal inclusive, or None.

    The goal tile may be impassable when `goal_ok_if_blocked` (e.g. a door tile
    or a pedestal), as long as a neighbor reaches it. `corners`: passable tiles whose
    corners can't be cut either (rocks planned to be bombed: they are still there).
    """
    h, w = cost.shape
    sc, sr = start
    gc, gr = goal
    if not (0 <= gc < w and 0 <= gr < h and 0 <= sc < w and 0 <= sr < h):
        return None

    def passable(c: int, r: int) -> bool:
        if (c, r) == goal and goal_ok_if_blocked:
            return True
        return 0 <= c < w and 0 <= r < h and cost[r, c] < INF

    def heur(c: int, r: int) -> float:
        dx, dy = abs(c - gc), abs(r - gr)
        return (dx + dy) + (math.sqrt(2) - 2) * min(dx, dy)

    open_heap = [(heur(sc, sr), 0.0, start)]
    came: dict[tuple[int, int], tuple[int, int]] = {}
    best = {start: 0.0}
    while open_heap:
        _, g, cur = heapq.heappop(open_heap)
        if cur == goal:
            path = [cur]
            while cur in came:
                cur = came[cur]
                path.append(cur)
            return path[::-1]
        if g > best.get(cur, INF):
            continue
        c, r = cur
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                if not dc and not dr:
                    continue
                nc, nr = c + dc, r + dr
                if not passable(nc, nr):
                    continue
                if dc and dr and not (passable(c + dc, r) and passable(c, r + dr)):
                    continue
                if dc and dr and corners is not None and (corners[r, c + dc] or corners[r + dr, c]):
                    continue
                step = math.sqrt(2) if dc and dr else 1.0
                tile_cost = 1.0 if (nc, nr) == goal and cost[nr, nc] == INF else cost[nr, nc]
                ng = g + step * tile_cost
                if ng < best.get((nc, nr), INF):
                    best[(nc, nr)] = ng
                    came[(nc, nr)] = cur
                    heapq.heappush(open_heap, (ng + heur(nc, nr), ng, (nc, nr)))
    return None


def distance_field(cost: np.ndarray, source: tuple[int, int]) -> np.ndarray:
    """Path cost from `source` to every tile (inf where unreachable), same moves as astar."""
    h, w = cost.shape
    dist = np.full((h, w), INF)
    sc, sr = source
    if not (0 <= sc < w and 0 <= sr < h):
        return dist
    dist[sr, sc] = 0.0
    heap = [(0.0, sc, sr)]
    while heap:
        d, c, r = heapq.heappop(heap)
        if d > dist[r, c]:
            continue
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                if not dc and not dr:
                    continue
                nc, nr = c + dc, r + dr
                if not (0 <= nc < w and 0 <= nr < h) or cost[nr, nc] == INF:
                    continue
                if dc and dr and (cost[r, c + dc] == INF or cost[r + dr, c] == INF):
                    continue
                nd = d + (math.sqrt(2) if dc and dr else 1.0) * cost[nr, nc]
                if nd < dist[nr, nc]:
                    dist[nr, nc] = nd
                    heapq.heappush(heap, (nd, nc, nr))
    return dist
