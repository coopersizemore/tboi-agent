"""Retracting (on/off) spikes: when each tile is down, and routes timed to cross them.

Measured over 100 logged runs (docs/spikes.md): `State` 0 is up and hurts, 1 is
down and safe, 60 updates each. Groups of tiles may flip at different times
("wave" rooms), but each tile keeps its own 60/60 cycle. They stay down for good
once the room's pressure plates are pressed; in a cleared room without a plate
they may go on cycling.
"""

from __future__ import annotations

import heapq
import math

import numpy as np

from agent.physics import MAX_VEL_PER_SPEED, VEL_TO_DISP
from bridge import schema as S

SPIKE_DOWN = 1              # State of a retracted tile
PERIOD = 60                 # updates a tile stays up, and stays down
OVERDUE = 10                # updates past a missed flip before the tile counts as stopped
MARGIN = 6                  # updates a tile must be down before arriving and after leaving
MARGINS = (MARGIN, 2, 0)    # tried in turn: a long strip leaves less to spare
LAUNCH = 5.0                # extra updates to get up to speed from a standstill
TURN = 3.0                  # extra updates to turn a corner on the spikes
DWELL = 20                  # updates a goal on the spikes must stay down after arriving
SHOOT_TIME = 45.0           # updates to clear a poop or fire in the way (rough)
HORIZON = 480               # updates to look ahead
DEPART_STEP = 3             # updates between the departure times tried
STEPS4 = ((1, 0), (-1, 0), (0, 1), (0, -1))

Tile = tuple[int, int]


class SpikeClock:
    """State and last flip of every on/off spike tile in the current room."""

    def __init__(self, mask: np.ndarray, states: np.ndarray, frame: int) -> None:
        self.mask = mask                                    # (h, w): on/off spikes
        self.up = mask & (states != SPIKE_DOWN)
        self.since = np.full(mask.shape, frame, np.int64)   # last flip, or first seen
        self.known = np.zeros(mask.shape, bool)             # has a flip been seen?
        self.plates_done = False                            # the room's plates are all pressed
        self.now = frame
        self.version = 0                                    # changes with every flip

    def update(self, states: np.ndarray, frame: int) -> None:
        up = self.mask & (states != SPIKE_DOWN)
        flipped = up != self.up
        self.up = up
        self.since[flipped] = frame
        self.known |= flipped
        self.version += int(flipped.any())

    def tick(self, frame: int, plates_done: bool) -> None:
        self.now, self.plates_done = frame, plates_done

    @property
    def stopped(self) -> np.ndarray:
        """Tiles that no longer cycle: a flip is overdue, or the plate is pressed."""
        stopped = self.now - self.since > PERIOD + OVERDUE
        if self.plates_done:
            stopped = stopped | ~self.up
        return self.mask & stopped

    @property
    def cycling(self) -> np.ndarray:
        return self.mask & ~self.stopped

    @property
    def floor(self) -> np.ndarray:
        """Tiles down for good: plain floor."""
        return self.stopped & ~self.up

    def windows(self) -> dict[Tile, float]:
        """{cycling tile: start of its current or next down window}; a window lasts
        PERIOD and comes round every 2 * PERIOD. Tiles not seen to flip yet are left out."""
        rows, cols = np.nonzero(self.cycling & self.known)
        return {(c, r): float(self.since[r, c] + (PERIOD if self.up[r, c] else 0))
                for r, c in zip(rows.tolist(), cols.tolist(), strict=True)}

    def down(self, tile: Tile, t0: float, t1: float) -> bool:
        """Is a cycling `tile` predicted to stay down over updates [t0, t1]?"""
        return stays_down(self.windows().get(tile), t0, t1)


def stays_down(start: float | None, t0: float, t1: float) -> bool:
    """`start`: the tile's entry in `SpikeClock.windows` (None: timing unknown)."""
    if start is None or t0 < start:
        return False
    return t1 <= start + 2 * PERIOD * ((t0 - start) // (2 * PERIOD)) + PERIOD


def frames_per_tile(speed: float) -> float:
    return 1.1 * S.TILE / (MAX_VEL_PER_SPEED * VEL_TO_DISP * max(speed, 0.1))


def timed_path(clock: SpikeClock, cost: np.ndarray, solid: np.ndarray, start: Tile, goal: Tile,
               speed: float, margin: int = MARGIN,
               shootable_cost: float = 6.0) -> list[tuple[Tile, float]] | None:
    """Earliest-arrival route as [(tile, update it is left for)], or None.

    Waiting is allowed on floor, and on a spike tile that stays down until the next one is
    (a wave slower than he walks). `solid`: tiles never to enter (permanent
    spikes, and on/off ones stuck up). The first entry is `start`; an entry's time
    is when the walk toward that tile's center begins. 4-connected, so a crossing
    never clips the corner of a neighboring tile.
    """
    h, w = cost.shape
    per, now = frames_per_tile(speed), float(clock.now)
    cyc, windows = clock.cycling.tolist(), clock.windows()
    passable = (np.isfinite(cost) & ~solid).tolist()
    shoots = (cost == shootable_cost).tolist()
    if not (0 <= start[0] < w and 0 <= start[1] < h):
        return None
    # Label: (time at the tile's center, serial, tile, direction walked, parent, departure)
    labels: list[tuple] = []
    heap: list[tuple[float, float, int]] = []      # (bound on the arrival, time, label)
    seen_floor: set[Tile] = set()
    seen_spike: set[tuple] = set()

    def push(t: float, tile: Tile, d: Tile, parent: int, depart: float) -> None:
        labels.append((t, tile, d, parent, depart))
        left = abs(tile[0] - goal[0]) + abs(tile[1] - goal[1])
        heapq.heappush(heap, (t + per * left, t, len(labels) - 1))

    push(now, start, (0, 0), -1, now)
    while heap:
        bound, t, i = heapq.heappop(heap)
        _, tile, d, _, _ = labels[i]
        if bound > now + HORIZON:
            return None
        c, r = tile
        on_spike = cyc[r][c]
        if on_spike:
            key = (tile, d, int(t) // 2)
            if key in seen_spike:
                continue
            seen_spike.add(key)
        else:
            if tile in seen_floor:
                continue
            seen_floor.add(tile)
        if tile == goal:
            out = []
            while i >= 0:
                _, tl, _, parent, depart = labels[i]
                out.append((tl, depart))
                i = parent
            return out[::-1]
        for nd in STEPS4:
            n = (c + nd[0], r + nd[1])
            nc, nr = n
            if not (0 <= nc < w and 0 <= nr < h):
                continue
            if n != goal and not passable[nr][nc]:
                continue
            shoot = shoots[nr][nc]
            dwell = DWELL if n == goal else 0
            turn = TURN if on_spike and d != (0, 0) and nd != d else 0.0
            if on_spike:
                # No standing on the spikes to shoot something, and no doubling back
                # to pass the time: braking takes far longer than a turn.
                if shoot or nd == (-d[0], -d[1]) != (0, 0):
                    continue
                arrive = t + per + turn
                # Still overlapping the tile being left for most of the way.
                if i != 0 and not stays_down(windows.get(tile), t, arrive + margin):
                    continue
                if cyc[nr][nc] and not stays_down(windows.get(n), t - margin,
                                                  arrive + margin + dwell):
                    if n not in windows:
                        continue
                    # Wait here for it to go down, if this one stays down that long.
                    go = windows[n] + margin
                    if t > go:
                        go += 2 * PERIOD * math.ceil((t - go) / (2 * PERIOD))
                    arrive = go + LAUNCH + per
                    if (not stays_down(windows.get(tile), t, arrive + margin)
                            or not stays_down(windows[n], go - margin, arrive + margin + dwell)):
                        continue
                    push(arrive, n, nd, i, go)
                    continue
                push(arrive, n, nd, i, t)
            elif cyc[nr][nc]:
                if n not in windows:
                    continue
                # Leave now or later in this down window, or during the next one.
                start_w = windows[n] + margin
                if t > start_w:
                    start_w += 2 * PERIOD * ((t - start_w) // (2 * PERIOD))
                spare = PERIOD - 2 * margin - LAUNCH - per - dwell
                for w0 in (start_w, start_w + 2 * PERIOD):
                    depart = max(t, w0)
                    while depart <= w0 + spare:
                        push(depart + LAUNCH + per, n, nd, i, depart)
                        depart += DEPART_STEP
            else:
                push(t + per + (SHOOT_TIME if shoot else 0.0), n, nd, i, t)
    return None


def way_off(clock: SpikeClock, cost: np.ndarray, solid: np.ndarray, start: Tile,
            shootable_cost: float = 6.0) -> list[Tile] | None:
    """Shortest way from a cycling tile to floor, over tiles that are down if possible."""
    h, w = cost.shape
    cyc = clock.cycling
    dist, came, heap = {start: 0.0}, {}, [(0.0, start)]
    while heap:
        g, tile = heapq.heappop(heap)
        if g > dist[tile]:
            continue
        c, r = tile
        if not cyc[r, c]:
            path = [tile]
            while path[-1] in came:
                path.append(came[path[-1]])
            return path[-2::-1]              # without the start
        for dc, dr in STEPS4:
            nc, nr = n = (c + dc, r + dr)
            if (not (0 <= nc < w and 0 <= nr < h) or cost[nr, nc] == math.inf
                    or solid[nr, nc] or cost[nr, nc] == shootable_cost):
                continue
            ng = g + (4.0 if cyc[nr, nc] and clock.up[nr, nc] else 1.0)
            if ng < dist.get(n, math.inf):
                dist[n], came[n] = ng, tile
                heapq.heappush(heap, (ng, n))
    return None
