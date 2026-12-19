"""Scripted baseline combat bot (SPEC §16 M2).

Each decision step:
- Shoot: at the nearest target, along the axis it lines up on, else its
  dominant axis.
- Move: try all 9 moves, roll the player forward ~10 updates with the fitted
  physics model, and score each trajectory: danger from projectiles, enemy
  contact, creep, bombs, lasers, walls and spikes, plus a pull toward a firing
  position (lined up with the target, a few tiles away). Pick the lowest cost.

Deliberately simple: it is the baseline every learned policy is compared to,
not the final fighter.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from agent.astar import COST_SHOOTABLE, INF, astar, distance_field, room_cost
from agent.navigation import avoid_spikes, direction_to_shoot
from agent.physics import predict, step_disp
from agent.world import Body, Enemy, World
from bridge import schema as S
from bridge.encode import CH

HORIZON = 10                 # game updates simulated per candidate move
PROJ_MARGIN = 10.0           # world units of clearance wanted from projectiles
ENEMY_MARGIN = 24.0          # ... from enemy bodies
AIRBORNE_MARGIN = 48.0       # ... from where a jumping (intangible) enemy will come down
BOMB_BLAST = S.BOMB_BLAST_RADIUS


FIRING_RANGES = (3.5, 2.5, 4.5, 2.0, 5.5, 1.5, 6.5)   # tiles from the target, preferred first
UNREACHABLE = 40.0                                    # goal cost for tiles with no path
SWITCH_TARGET = 1.5      # tiles closer (on foot) another enemy must be to switch to it
SWITCH_SPOT = 2.0        # how much better (score) a new firing spot must be to switch
SAME_ENEMY = 50.0        # world units: an enemy this close to last step's target is it
SPIKE_COST = 15.0        # per trajectory point on a spike tile (a full heart each touch)
HOPEFUL_OFFSET = 2.0     # tiles: off-axis shots only at enemies this close to the line
LINE_UP = 12.0           # world units off a blocker's axis that still counts as lined up
PASS_THROUGH = 0.25      # weight of a move's end point vs the best point it passes through
STALL_STEPS = 90         # decision steps (6 s) without moving or hurting anything
STALL_MOVE = 40.0        # world units of movement that count as not stalled


@dataclass
class CombatDebug:
    target: Enemy | None = None
    goal: tuple[float, float] | None = None
    cost: float = 0.0
    blocker: tuple[int, int] | None = None   # poop/fire on the way to the firing spot


class BaselineCombat:
    def __init__(self) -> None:
        self.last_move = 0
        self.debug = CombatDebug()
        self.chase_xy: tuple[float, float] | None = None
        self.spot: tuple[float, float] | None = None
        self.steps = 0
        self.stall: tuple[int, float, float, float] | None = None   # (step, x, y, target hp)
        self.banned: set[tuple[int, int]] = set()   # firing spot tiles that led nowhere

    def observe(self, obs: dict) -> None:
        """The encoded observation (PolicyCombat uses it; the scripted bot reads `World`)."""

    def reset(self) -> None:
        self.chase_xy = self.spot = None
        self.stall = None
        self.banned.clear()

    def _check_stall(self, grid, p: Body, targets: list[Enemy]) -> None:
        """Give up on a firing spot after a while of neither moving nor hurting anything.

        Something about the spot doesn't work (can't be reached, or the shot
        doesn't land): ban it for this room so another one gets picked.
        """
        self.steps += 1
        hp = sum(e.hp for e in targets)
        s = self.stall
        if (s is None or math.hypot(p.x - s[1], p.y - s[2]) > STALL_MOVE
                or hp < s[3] - 0.5):
            self.stall = (self.steps, p.x, p.y, hp)
        elif self.steps - s[0] > STALL_STEPS:
            if self.spot is not None:
                self.banned.add(grid.tile_of(*self.spot))
                self.spot = None
            self.stall = (self.steps, p.x, p.y, hp)

    def act(self, world: World) -> tuple[int, int]:
        p, grid = world.player, world.grid
        can_fly = bool(world.stats.get("can_fly"))
        # Plan on foot without crossing spikes: a spike costs a full heart, and
        # the walk term (a 25-per-tile path cost) used to outweigh it, so the bot
        # walked over spikes toward a firing spot on the far side.
        cost = avoid_spikes(grid, room_cost(world))
        here = grid.tile_of(p.x, p.y)
        from_player = distance_field(cost, here)

        # Shoot the nearest target with a clear line of fire; walk toward the one
        # that's nearest on foot (around rocks, not through them).
        targets = world.targets
        visible = [e for e in targets if _clear_shot(grid, p.x, p.y, e)]
        shoot_at = min(visible, key=lambda e: p.dist(e.x, e.y)) if visible else None
        chase = self._pick_chase(grid, from_player, targets)
        shoot = self._shoot(p, shoot_at)
        self._check_stall(grid, p, targets)

        blocker = None
        if chase is None:
            goal = grid.center(grid.w // 2, grid.h // 2)
            self.chase_xy = self.spot = None
        else:
            goal = self._firing_spot(grid, from_player, chase, can_fly)
            self.chase_xy, self.spot = (chase.x, chase.y), goal
            # The distance field walks through poop and fires (they can be shot
            # away), but the player can't: if one is on the way, go shoot it.
            # (Seen: 800 steps standing still in front of the poop that sealed
            # off the enemies' pocket, firing off-axis into a rock.)
            blocker = _blocker_on_path(grid, cost, here, grid.tile_of(*goal))
            if blocker is not None:
                goal = _line_up_spot(grid, from_player, blocker, can_fly) or goal
                if shoot_at is None or not _on_axis(p, shoot_at):
                    shoot = _shoot_tile(grid, p, blocker)
        to_goal = distance_field(cost, grid.tile_of(*goal))
        move, best = self._best_move(world, p, goal, to_goal, weight=1.0 if chase else 0.3)
        self.last_move = move
        self.debug = CombatDebug(chase, goal, best, blocker)
        return move, shoot

    # ------------------------------------------------------------------ shooting

    @staticmethod
    def _shoot(p: Body, target: Enemy | None) -> int:
        if target is None:
            return 0
        dx, dy = target.x - p.x, target.y - p.y
        tol = _axis_tol(target)
        if abs(dx) <= tol:
            return S.SHOOT.index("S") if dy > 0 else S.SHOOT.index("N")
        if abs(dy) <= tol:
            return S.SHOOT.index("E") if dx > 0 else S.SHOOT.index("W")
        return direction_to_shoot(dx, dy)

    # ------------------------------------------------------------------ positioning

    def _pick_chase(self, grid, from_player: np.ndarray, targets: list[Enemy]) -> Enemy | None:
        """Nearest target on foot, but stick with last step's unless another is clearly closer.

        Without this, two enemies at about the same distance make the choice
        flip every step and the player walks back and forth between them.
        """
        if not targets:
            return None
        dist = {id(e): walk_dist(grid, from_player, e) for e in targets}
        best = min(targets, key=lambda e: dist[id(e)])
        if self.chase_xy is not None:
            px, py = self.chase_xy
            prev = min(targets, key=lambda e: math.hypot(e.x - px, e.y - py))
            if (math.hypot(prev.x - px, prev.y - py) < SAME_ENEMY
                    and dist[id(prev)] <= dist[id(best)] + SWITCH_TARGET):
                return prev
        return best

    def _firing_spot(self, grid, from_player: np.ndarray, target: Enemy,
                     can_fly: bool) -> tuple[float, float]:
        """A reachable point lined up with the target, with nothing solid in between."""
        best, best_score = None, math.inf
        keep, keep_score = None, math.inf
        for rank, k in enumerate(FIRING_RANGES):
            for ux, uy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                x, y = target.x + ux * k * S.TILE, target.y + uy * k * S.TILE
                c, r = grid.tile_of(x, y)
                if not grid.walkable(c, r, can_fly) or from_player[r, c] == math.inf:
                    continue
                if (c, r) in self.banned:
                    continue
                if not _clear_line(grid, x, y, target.x, target.y):
                    continue
                score = from_player[r, c] + 0.75 * rank
                if score < best_score:
                    best, best_score = (x, y), score
                if self.spot and math.hypot(x - self.spot[0], y - self.spot[1]) < S.TILE:
                    if score < keep_score:
                        keep, keep_score = (x, y), score
        if keep is not None and keep_score <= best_score + SWITCH_SPOT:
            return keep                   # still valid and not much worse: don't flip
        if best is not None:
            return best
        self.banned.clear()               # all banned: try them again from next step
        # No lined-up spot reachable (e.g. the target is across spikes): get as
        # close as we can on foot and wait for it to come into line.
        reach = [(c, r) for r in range(grid.h) for c in range(grid.w)
                 if from_player[r, c] < INF and grid.walkable(c, r, can_fly)]
        if reach:
            c, r = min(reach, key=lambda t: math.dist(grid.center(*t), (target.x, target.y)))
            return grid.center(c, r)
        return (target.x, target.y)

    # ------------------------------------------------------------------ dodging

    def _best_move(self, world: World, p: Body, goal, to_goal: np.ndarray,
                   weight: float) -> tuple[int, float]:
        speed = float(world.stats.get("speed", 1.0))
        can_fly = bool(world.stats.get("can_fly"))
        grid = world.grid
        threats = _Threats(world, can_fly)

        def goal_term(x: float, y: float) -> float:
            c, r = grid.tile_of(x, y)
            walk = to_goal[r, c] if grid.inside(c, r) else math.inf
            if walk == math.inf:
                walk = UNREACHABLE
            return walk + 0.5 * math.hypot(goal[0] - x, goal[1] - y) / S.TILE

        best, best_cost = 0, math.inf
        for move in range(S.N_MOVE):
            traj = predict(p.x, p.y, p.vx, p.vy, move, speed, HORIZON)
            cost, reach = threats.cost(traj, p.r)
            # The motion model ignores collisions: judge the move by where the
            # player stops (last free point), not by a point past an obstacle.
            end = traj[reach - 1] if reach else (p.x, p.y)
            # Credit the move with the best point it passes through, plus a bit
            # of where it ends. Judging by the end point alone, every move past
            # the mouth of a 1-tile gap overshot it or hit the rock beside it,
            # so standing still scored best (3600 steps next to a Horf).
            here = goal_term(*end)
            best_on_way = min([goal_term(x, y) for x, y in traj[:reach]], default=here)
            cost += weight * (best_on_way + PASS_THROUGH * (here - best_on_way))
            if move == self.last_move:
                cost -= 0.15                       # damp dithering between moves
            if cost < best_cost:
                best, best_cost = move, cost
        return best, best_cost


def walk_dist(grid, field: np.ndarray, e: Enemy) -> float:
    c, r = grid.tile_of(e.x, e.y)
    d = field[r, c] if grid.inside(c, r) else math.inf
    # Enemies often stand on (or fly over) tiles we can't enter: fall back to
    # the nearest reachable neighbour, then to straight-line distance.
    if d == math.inf:
        near = [field[rr, cc] for cc in range(c - 1, c + 2) for rr in range(r - 1, r + 2)
                if grid.inside(cc, rr)]
        d = min(near, default=math.inf) + 1
    return d if d != math.inf else 100 + math.hypot(e.x, e.y) / S.TILE


def _blocker_on_path(grid, cost: np.ndarray, start: tuple[int, int],
                     goal: tuple[int, int]) -> tuple[int, int] | None:
    """First shootable obstacle (poop, TNT, fireplace) on the walking route, if any."""
    if start == goal or not grid.inside(*goal) or not (cost == COST_SHOOTABLE).any():
        return None
    path = astar(cost, start, goal, goal_ok_if_blocked=False)
    if path is None:
        return None
    return next(((c, r) for c, r in path[1:] if cost[r, c] == COST_SHOOTABLE), None)


def _line_up_spot(grid, from_player: np.ndarray, tile: tuple[int, int],
                  can_fly: bool) -> tuple[float, float] | None:
    """Nearest reachable tile next to `tile` on one axis, to shoot it from."""
    best, best_d = None, INF
    c, r = tile
    for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nc, nr = c + dc, r + dr
        if grid.walkable(nc, nr, can_fly) and from_player[nr, nc] < best_d:
            best, best_d = (nc, nr), from_player[nr, nc]
    return grid.center(*best) if best else None


def _shoot_tile(grid, p: Body, tile: tuple[int, int]) -> int:
    """Shoot at a grid obstacle once lined up with it on an axis, else hold fire."""
    bx, by = grid.center(*tile)
    dx, dy = bx - p.x, by - p.y
    if abs(dx) > LINE_UP and abs(dy) > LINE_UP:
        return 0
    return direction_to_shoot(dx, dy)


def _axis_tol(e: Body) -> float:
    return e.r + 8


def _on_axis(p: Body, e: Body) -> bool:
    tol = _axis_tol(e)
    return abs(e.x - p.x) <= tol or abs(e.y - p.y) <= tol


def _blocks_tears(grid, c: int, r: int) -> bool:
    """Wall, rock or closed door: tears stop here. (Poop and fires break, so they don't count.)"""
    if not grid.inside(c, r):
        return True
    return grid.has(c, r, "wall") or grid.has(c, r, "rock") or grid.has(c, r, "door_closed")


def _clear_line(grid, x0: float, y0: float, x1: float, y1: float) -> bool:
    n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 10))
    end = grid.tile_of(x1, y1)
    for i in range(1, n):
        c, r = grid.tile_of(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n)
        if (c, r) != end and _blocks_tears(grid, c, r):
            return False
    return True


def _clear_shot(grid, px: float, py: float, e: Enemy) -> bool:
    """Would the tear we'd fire (along one axis) get to the enemy without hitting a rock?"""
    dx, dy = e.x - px, e.y - py
    tol = _axis_tol(e)
    if abs(dx) <= tol or abs(dy) <= tol:
        return _clear_line(grid, px, py, e.x, e.y)
    # Off-axis: the tear flies straight along the dominant axis, past the enemy
    # unless it moves into the line. Only worth it when the enemy is near the
    # line and the tear has room to fly on past its row/column; otherwise the
    # tear just splashes on a rock (it looked like the bot was shooting rocks).
    if min(abs(dx), abs(dy)) > HOPEFUL_OFFSET * S.TILE:
        return False
    if abs(dx) >= abs(dy):
        ex, ey = e.x + math.copysign(S.TILE, dx), py
    else:
        ex, ey = px, e.y + math.copysign(S.TILE, dy)
    return _clear_line(grid, px, py, ex, ey) and not _blocks_tears(grid, *grid.tile_of(ex, ey))


class _Threats:
    """Everything that can hurt, pre-extracted once per decision step."""

    def __init__(self, world: World, can_fly: bool):
        p = world.player
        self.start = (p.x, p.y)
        self.grid = world.grid
        self.can_fly = can_fly
        self.projectiles = world.projectiles
        self.enemies = ([e for e in world.enemies if e.active and e.tangible] + world.fires
                        + world.slots)
        # Intangible but active: mid-jump (Monstro, leaping spiders) or burrowed.
        # They come back down roughly where they are now, so keep clear.
        self.airborne = [e for e in world.enemies if e.active and not e.tangible]
        raw = world.raw
        self.creep = [] if can_fly else [(c["x"], c["y"], c["size"]) for c in raw.get("creep", [])]
        self.bombs = [(b["x"], b["y"], BOMB_BLAST * (b.get("radius_mult") or 1.0),
                       b.get("age", 0)) for b in raw.get("bombs", [])]
        self.lasers = [(la["x"], la["y"], la.get("ex", la["x"]), la.get("ey", la["y"]),
                        la.get("size", 6)) for la in raw.get("lasers", [])
                       if not la.get("circle")]

    def cost(self, traj: list[tuple[float, float]], pr: float) -> tuple[float, int]:
        """(danger along the trajectory, number of points reached before an obstacle)."""
        g = self.grid
        total = 0.0
        k = 0.7 * pr                              # hitbox corners, not just the center
        reach = len(traj)
        stop = None                               # where the player stops on hitting something
        for t, (x, y) in enumerate(traj, start=1):
            w = 1.0 if t <= 4 else 0.6
            if stop is None and not all(
                    g.walkable(*g.tile_of(x + ox, y + oy), self.can_fly)
                    for ox, oy in ((0, 0), (-k, -k), (k, -k), (-k, k), (k, k))):
                total += 2.0 * w                  # pressing into a wall or obstacle
                reach = t - 1
                stop = traj[t - 2] if t > 1 else self.start
            if stop is not None:
                # Blocked: the player stays put for the rest of the horizon and
                # is still exposed there. (Cutting the trajectory short instead
                # made "push into the wall" look safer than walking away.)
                x, y = stop
            c, r = g.tile_of(x, y)
            if g.classes[r, c, CH["spikes"]]:
                total += SPIKE_COST * w
            for pj in self.projectiles:
                dx, dy = step_disp(pj.vx, pj.vy, t)
                d = math.hypot(pj.x + dx - x, pj.y + dy - y) - pj.r - pr
                if d < PROJ_MARGIN:
                    total += 12.0 * w * (PROJ_MARGIN - d) / PROJ_MARGIN
            for e in self.enemies:
                dx, dy = step_disp(e.vx, e.vy, t)
                d = math.hypot(e.x + dx - x, e.y + dy - y) - e.r - pr
                if d < ENEMY_MARGIN:
                    total += 8.0 * w * (ENEMY_MARGIN - d) / ENEMY_MARGIN
            for cx, cy, cs in self.creep:
                if math.hypot(cx - x, cy - y) < cs + pr:
                    total += 1.5 * w
            for e in self.airborne:
                d = math.hypot(e.x - x, e.y - y) - e.r - pr
                if d < AIRBORNE_MARGIN:
                    total += 6.0 * w * (AIRBORNE_MARGIN - d) / AIRBORNE_MARGIN
            for bx, by, rad, _age in self.bombs:
                d = math.hypot(bx - x, by - y)
                if d < rad + pr:
                    # Graded, so every spot in the blast has a way out (flat cost
                    # left the bot sitting in a corner while bombs went off).
                    total += 10.0 * w * (1.0 + (rad + pr - d) / (rad + pr))
            for sx, sy, ex, ey, size in self.lasers:
                if _seg_dist(x, y, sx, sy, ex, ey) < size + pr + 6:
                    total += 12.0 * w
        return total, reach


def _seg_dist(px, py, ax, ay, bx, by) -> float:
    vx, vy = bx - ax, by - ay
    vv = vx * vx + vy * vy
    t = 0.0 if vv < 1e-9 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / vv))
    return math.hypot(px - ax - t * vx, py - ay - t * vy)
