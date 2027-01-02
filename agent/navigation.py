"""Path following inside a room: A* to a tile, then steer with the 8 move directions."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from agent.astar import COST_SHOOTABLE, INF, astar
from agent.physics import FRICTION, VEL_TO_DISP, glide
from agent.spikes import LAUNCH, MARGINS, SpikeClock, timed_path, way_off
from agent.world import World
from bridge import schema as S
from bridge.encode import GRID_TNT

ARRIVE_DIST = 12.0          # world units from the goal tile's center
STUCK_STEPS = 45            # decision steps (3 s) without getting closer
PROGRESS_EPS = 8.0          # world units that count as progress
TIMED_LIMIT = 300           # decision steps (20 s) for a timed spike route before giving it up
AHEAD = 12                  # updates he may be ahead of a crossing's schedule
WAIT_BACK = 8.0             # world units to wait back from the spikes' side of the tile
# Slide after release, per unit of Velocity (`physics.glide`).
COAST = VEL_TO_DISP * (FRICTION / (1 - FRICTION) + 0.5)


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
        self.over_spikes = False    # this step's route crosses plain spikes on purpose
        # Timed spike routes (agent/spikes.py)
        self.crossing: list[tuple[int, int]] = []   # tiles left to walk, ending on floor
        self.escaping = False                       # crossing is just the way off the spikes
        self.cross_step = 0
        self.launch: tuple | None = None            # (goal, floor tile to leave from, spike tile)
        self.plan: tuple | None = None              # (key, route): the last timed search
        self.timed_goal: tuple[int, int] | None = None
        self.timed_since = 0
        self.timed_failed: set[tuple[int, int]] = set()

    def reset(self) -> None:
        self.goal = None
        self.path = None
        self.crossing = []
        self.launch = None
        self.plan = None
        self.timed_goal = None
        self.timed_failed = set()

    def to_tile(self, world: World, cost: np.ndarray, goal: tuple[int, int], step: int,
                arrive: float = ARRIVE_DIST, allow_spikes: bool = True) -> NavResult:
        """Walk to `goal`. Routes avoid spikes entirely when they can; with
        `allow_spikes` False there is no route if spikes are the only way.
        Retracting spikes are crossed while they're down, whatever `allow_spikes`."""
        grid = world.grid
        p = world.player
        gx, gy = grid.center(*goal)
        dist = math.hypot(gx - p.x, gy - p.y)
        if self.crossing:
            if 0 < step - self.cross_step <= 2:
                return self.cross(world, cost, step)
            self.crossing = []                       # something else had control meanwhile
        start = grid.tile_of(p.x, p.y)
        if dist > arrive and self._needs_timing(world, cost, start, goal):
            res = self._timed(world, cost, start, goal, step)
            if res is not None:
                return res
        return self._walk(world, cost, goal, step, arrive, allow_spikes)

    def _walk(self, world: World, cost: np.ndarray, goal: tuple[int, int], step: int,
              arrive: float, allow_spikes: bool, stop_at: tuple[float, float] | None = None,
              ) -> NavResult:
        """`stop_at`: a point on the goal tile to brake to, for a stop beside spikes."""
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
            # Not diagonally past a poop or barrel: he got stuck between two that touch.
            shoot = cost == COST_SHOOTABLE
            # The A* spike cost alone still let diagonal steps clip a spike's corner.
            path = astar(avoid_spikes(grid, cost), start, goal, corners=shoot)
            if path is None and allow_spikes:
                path = astar(cost, start, goal, corners=shoot)
                self.over_spikes = path is not None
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
        # A TNT barrel earlier still, once it is straight ahead: it is shot from 3 tiles away.
        for i in (2, 3):
            if len(path) > i and tnt_at(world, path[i]) and _in_line(path[:i + 1]):
                return NavResult(0, "blocked", path[i])
        # Look ahead to the furthest of the next 3 tiles reachable in a straight line.
        wp = nxt
        for cand in path[2:4]:
            if _straight_clear(grid, cost, (p.x, p.y), cand):
                wp = cand
            else:
                break
        if stop_at is not None and wp == goal:
            return NavResult(brake_to(world, *stop_at), "moving")
        wx, wy = grid.center(*wp)
        return NavResult(direction_to_move(wx - p.x, wy - p.y), "moving")


    # ------------------------------------------------------------ retracting spikes

    def _needs_timing(self, world: World, cost: np.ndarray, start: tuple[int, int],
                      goal: tuple[int, int]) -> bool:
        """Are retracting spikes the only way to `goal`?"""
        clock, grid = world.spike_clock, world.grid
        if clock is None or start == goal or goal in self.timed_failed:
            return False
        cyc = clock.cycling
        if not cyc.any() or not grid.inside(*start):
            return False
        # (The goal itself may be a spike tile: A* always lets it be entered.)
        if (not cyc[goal[1], goal[0]] and not cyc[start[1], start[0]]
                and astar(avoid_spikes(grid, cost), start, goal) is not None):
            return False
        return astar(over_cycling(world, cost), start, goal) is not None

    def _timed(self, world: World, cost: np.ndarray, start: tuple[int, int],
               goal: tuple[int, int], step: int) -> NavResult | None:
        """One step along a timed route. None: there is none, use the plain route."""
        clock, grid, p = world.spike_clock, world.grid, world.player
        cyc = clock.cycling
        if goal != self.timed_goal:
            self.timed_goal, self.timed_since, self.launch = goal, step, None
        if step - self.timed_since > TIMED_LIMIT:
            self.timed_failed.add(goal)              # never stuck, even at the cost of a hit
            return None

        # Walk to the tile chosen to leave from without choosing again on the way.
        if self.launch is not None and self.launch[0] == goal and start != self.launch[1]:
            if math.dist(self._wait_spot(world), (p.x, p.y)) < S.TILE / 2:
                start = self.launch[1]               # a fast Isaac can't stop more exactly
        if self.launch is not None and self.launch[0] == goal and start != self.launch[1]:
            res = self._to_launch(world, cost, step)
            if res.status != "no_path":
                return res
        self.launch = None

        solid = grid.spikes & ~cyc
        speed = float(world.stats.get("speed", 1.0))
        route = self._route(clock, cost, solid, start, goal, speed)
        if cyc[start[1], start[0]]:                  # already on them
            tiles = [t for t, _ in route[1:]] if route is not None else None
            return self._start_crossing(world, cost, step, tiles)
        if route is None:
            if (cyc & ~clock.known).any():           # wait to see them flip (2 s at most)
                return NavResult(brake_to(world, *grid.center(*start)), "moving")
            self.timed_failed.add(goal)              # too wide to cross in one go
            return None
        first = next((i for i, (t, _) in enumerate(route) if i and cyc[t[1], t[0]]), None)
        if first is None:
            return None
        self.launch = (goal, route[first - 1][0], route[first][0])
        if start != self.launch[1]:
            res = self._to_launch(world, cost, step)
            return res if res.status != "no_path" else None
        # On the last floor tile: go if the time is right and he's lined up.
        (lx, ly), ahead = grid.center(*start), self.launch[2]
        off = abs(p.y - ly) if ahead[0] != start[0] else abs(p.x - lx)
        if route[first][1] - clock.now < 1 and off <= _reach(speed):
            return self._start_crossing(world, cost, step, [t for t, _ in route[first:]])
        return NavResult(brake_to(world, *self._wait_spot(world)), "moving")

    def _route(self, clock: SpikeClock, cost: np.ndarray, solid: np.ndarray,
               start: tuple[int, int], goal: tuple[int, int], speed: float):
        """timed_path, searched again only after a flip or once it's time to leave."""
        key = (id(clock), clock.version, start, goal, speed, int(np.isfinite(cost).sum()))
        if self.plan is not None and self.plan[0] == key:
            route = self.plan[1]
            cyc = clock.cycling
            leave = next((t for i, ((c, r), t) in enumerate(route or ()) if i and cyc[r, c]), None)
            if route is None or (leave is not None and clock.now < leave):
                return route
        for margin in MARGINS:
            route = timed_path(clock, cost, solid, start, goal, speed, margin, COST_SHOOTABLE)
            if route is not None:
                break
        self.plan = (key, route)
        return route

    def _wait_spot(self, world: World) -> tuple[float, float]:
        """Where to wait on the launch tile: a little back from the spikes ahead."""
        grid = world.grid
        _, (c, r), (sc, sr) = self.launch
        x, y = grid.center(c, r)
        back = 0.0 if grid.spiky(2 * c - sc, 2 * r - sr) else WAIT_BACK
        return x - back * (sc - c), y - back * (sr - r)

    def _to_launch(self, world: World, cost: np.ndarray, step: int) -> NavResult:
        return self._walk(world, cost, self.launch[1], step, 0.0, False, self._wait_spot(world))

    def _start_crossing(self, world: World, cost: np.ndarray, step: int,
                        tiles: list[tuple[int, int]] | None) -> NavResult | None:
        """Commit to `tiles` up to the first floor tile (None: just get off the spikes)."""
        cyc = world.spike_clock.cycling
        self.launch = None
        self.escaping = tiles is None
        if tiles is None:
            p = world.player
            tiles = way_off(world.spike_clock, cost, world.grid.spikes & ~cyc,
                            world.grid.tile_of(p.x, p.y), COST_SHOOTABLE)
            if not tiles:
                return None
        end = next((i for i, (c, r) in enumerate(tiles) if not cyc[r, c]), len(tiles) - 1)
        self.crossing = tiles[:end + 1]
        self.cross_step = step
        return self.cross(world, cost, step)

    def cross(self, world: World, cost: np.ndarray, step: int) -> NavResult:
        """Keep walking the committed crossing: straight along the tiles, stopping only
        while the next one is still up."""
        grid, clock, p = world.grid, world.spike_clock, world.player
        cur = grid.tile_of(p.x, p.y)
        if clock is None or not grid.inside(*cur):
            self.crossing = []
            return NavResult(0, "moving")
        speed = float(world.stats.get("speed", 1.0))
        sx, sy = p.x + COAST * p.vx, p.y + COAST * p.vy      # where he'd slide to a stop
        self.cross_step = step
        while self.crossing and cur == self.crossing[0]:
            if len(self.crossing) > 1:
                (c, r), (nc, _) = self.crossing[0], self.crossing[1]
                cx, cy = grid.center(c, r)
                off = abs(sy - cy) if nc != c else abs(sx - cx)
                if off > 2 * _reach(speed):
                    break                             # a corner: not far enough round it yet
            self.crossing.pop(0)
        if not self.crossing:                         # landed
            return NavResult(brake_to(world, *grid.center(*cur)), "moving")
        c, r = self.crossing[0]
        if not self.escaping and cur != (c, r) and clock.up[r, c]:
            due = clock.windows().get((c, r))
            if due is not None and (due - clock.now <= AHEAD     # early: a moment's pause
                                    or clock.down(cur, clock.now, due + LAUNCH)):    # planned
                return NavResult(brake_to(world, *grid.center(*cur)), "moving")
            self.crossing = []                                   # not what was planned
            if clock.cycling[cur[1], cur[0]]:
                out = self._start_crossing(world, cost, step, None)
                if out is not None:
                    return out
            return NavResult(brake_to(world, *grid.center(*cur)), "moving")
        cx, cy = grid.center(c, r)
        dx, dy = c - cur[0], r - cur[1]
        if abs(dx) + abs(dy) != 1:                    # on it, or bumped off the line
            return NavResult(direction_to_move(cx - sx, cy - sy), "moving")
        if len(self.crossing) == 1 and grid.spiky(c + dx, r + dy):
            # Landing with more spikes behind it: brake in time (at speed 2 he slides 1.7 tiles).
            return NavResult(brake_to(world, cx, cy), "moving")
        ex, ey = cx - sx, cy - sy                     # drift off the line counts the slide
        tol = _reach(speed)
        if dx:
            return NavResult(direction_to_move(dx, math.copysign(1, ey) if abs(ey) > tol else 0),
                             "moving")
        return NavResult(direction_to_move(math.copysign(1, ex) if abs(ex) > tol else 0, dy),
                         "moving")


def _reach(speed: float) -> float:
    """How exactly he can be stopped: half the slide of the shortest key press."""
    return max(9.0, 8.5 * speed)


def brake_to(world: World, x: float, y: float) -> int:
    """The move whose press now, then release, comes to rest nearest to (x, y).

    He slides about 29 units after letting go at speed 1, enough to end up on the
    next tile, so stopping beside spikes has to start early.
    """
    p, speed, grid = world.player, float(world.stats.get("speed", 1.0)), world.grid
    col, row = grid.tile_of(x, y)
    spikes = [grid.center(c, r) for c in range(col - 1, col + 2) for r in range(row - 1, row + 2)
              if (c, r) != (col, row) and grid.spiky(c, r)]
    reach = S.TILE / 2 + HITBOX + 2

    def miss(move: int) -> float:
        px, py, vx, vy = glide(p.x, p.y, p.vx, p.vy, move, speed, 2)
        rx, ry = px + COAST * vx, py + COAST * vy
        over = any(max(abs(rx - sx), abs(ry - sy)) < reach for sx, sy in spikes)
        return math.hypot(rx - x, ry - y) + (S.TILE if over else 0.0)

    return min(range(S.N_MOVE), key=lambda m: (miss(m) + (1.0 if m else 0.0), m))


def over_cycling(world: World, cost: np.ndarray) -> np.ndarray:
    """`cost` with permanent spikes impassable and retracting ones passable (untimed)."""
    out = avoid_spikes(world.grid, cost)
    if world.spike_clock is None:
        return out
    cyc = world.spike_clock.cycling & np.isfinite(cost)
    if out is cost:
        out = cost.copy()
    out[cyc] = 1.0
    return out


def fire_at(world: World, tile: tuple[int, int]) -> bool:
    """Is there a fireplace (an entity, not a grid tile) on `tile`?"""
    g = world.grid
    return any(g.tile_of(f.x, f.y) == tile for f in world.fires)


def tnt_at(world: World, tile: tuple[int, int]) -> bool:
    g = world.grid
    return g.has(*tile, "shootable") and int(g.types[tile[1], tile[0]]) == GRID_TNT


def _in_line(tiles: list[tuple[int, int]]) -> bool:
    return len({c for c, _ in tiles}) == 1 or len({r for _, r in tiles}) == 1


def avoid_spikes(grid, cost: np.ndarray) -> np.ndarray:
    """`cost` with spike tiles impassable (a copy, only if there are any)."""
    if not grid.spikes.any():
        return cost
    out = cost.copy()
    out[grid.spikes] = INF
    return out


def crosses_spikes(grid, start: tuple[float, float], end: tuple[float, float]) -> bool:
    """Does the straight walk from `start` to `end` pass over a spike tile?"""
    (sx, sy), (ex, ey) = start, end
    n = max(2, int(math.hypot(ex - sx, ey - sy) / 8))
    for i in range(n + 1):
        c, r = grid.tile_of(sx + (ex - sx) * i / n, sy + (ey - sy) * i / n)
        if grid.spiky(c, r):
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
            if grid.spikes[r, c]:
                return False
    return True
