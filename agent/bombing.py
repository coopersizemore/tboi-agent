"""Where to put a bomb, and how to get clear of it (TASKS S3, S4, S9).

The player's bombs go off 44-45 updates after they are placed (46 logged). Rocks whose center
was up to 80 units away always broke, at 90 one of four did (tools in docs/spikes.md "Player
bombs"). They hurt Isaac like any other bomb.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from agent.astar import COST_FLOOR, COST_SHOOTABLE, INF, astar, distance_field
from agent.navigation import avoid_spikes, direction_to_shoot
from agent.world import World
from bridge import schema as S
from bridge.encode import CH, GRID_TNT

GRID_ROCK, GRID_ROCK_TINTED, GRID_ROCK_BOMB, GRID_ROCK_ALT = 2, 4, 5, 6
GRID_ROCK_SS, GRID_ROCK_SPIKED, GRID_ROCK_GOLD = 22, 25, 27
TINTED = (GRID_ROCK_TINTED, GRID_ROCK_SS)
# What a bomb removes. Not metal blocks (3), key blocks (11), statues (21) or pillars (24).
BREAKABLE = (GRID_ROCK, GRID_ROCK_TINTED, GRID_ROCK_BOMB, GRID_ROCK_ALT, GRID_ROCK_SS,
             GRID_ROCK_SPIKED, GRID_ROCK_GOLD)

SPIKED_COST = 2.0         # path tiles more he walks to not stand right beside a spiked rock
BREAK_REACH = 60.0        # world units, bomb to rock center: a neighbor, diagonals included
CLEAR_OF_BLAST = 115.0    # world units: he was hit from 86 away
WELL_CLEAR = 130.0        # better, if he can make it: after he took Magic Mushroom, his own
#                           bombs hit him 6 times from 107-115 away (he is bigger; the logged
#                           size isn't)
CHAIN_REACH = 95.0        # a TNT barrel this close to an explosion goes off too
RUN_TILES = 6.0           # path tiles he can cover before it goes off, per unit of speed
BREACH_COST = 12.0        # A* cost of a rock he would have to bomb
TNT_STANDOFF = 3          # tiles away to shoot a barrel from
TNT_SHOT_TILES = 6        # and at most
FIRE_OFF = 10.0           # world units a fireplace may stand off the middle of its tile
FIRE_SHOT_TILES = 4       # tiles away at most to shoot a fireplace from


@dataclass(frozen=True)
class Breach:
    kind: str                       # "bomb": put one on `stand`; "tnt": shoot from `stand`
    stand: tuple[int, int]
    target: tuple[int, int]         # the rock or barrel
    shoot: int = 0


def tnt_tiles(world: World) -> list[tuple[int, int]]:
    g = world.grid
    return [(c, r) for c, r in g.tiles_of_type(GRID_TNT) if g.has(c, r, "shootable")]


def standing(world: World) -> list[tuple[int, int]]:
    """Rocks a bomb would break that still stand."""
    g = world.grid
    rocks = np.isin(g.types, BREAKABLE) & (g.classes[..., CH["rock"]] > 0)
    return [(int(c), int(r)) for r, c in zip(*np.nonzero(rocks), strict=True)]


def tinted_rocks(world: World) -> list[tuple[int, int]]:
    """Tinted rocks still standing (a player sees the mark on them)."""
    g = world.grid
    return [t for kind in TINTED for t in g.tiles_of_type(kind) if g.has(*t, "rock")]


def rocks_if_all_broke(world: World, cost: np.ndarray) -> list[tuple[int, int]]:
    """Tinted rocks he could walk to if every rock here broke (Hagalaz)."""
    tinted = tinted_rocks(world)
    if not tinted:
        return []
    g, p = world.grid, world.player
    cost = cost.copy()
    cost[np.isin(g.types, BREAKABLE) & (g.classes[..., CH["rock"]] > 0)] = 1.0
    field = walk_field(world, cost, g.tile_of(p.x, p.y))
    return [(c, r) for c, r in tinted if field[r, c] < INF]


def walk_field(world: World, cost: np.ndarray, start: tuple[int, int]) -> np.ndarray:
    """Path cost from `start` on plain floor: no spikes, nothing to shoot through."""
    c = avoid_spikes(world.grid, cost).copy()
    c[(cost >= COST_SHOOTABLE) & (cost < INF)] = INF
    return distance_field(c, start)


def blasts(world: World, at: tuple[float, float]) -> list[tuple[float, float]]:
    """Centers of what goes off with a bomb at `at`: itself and the barrels it sets off."""
    out, left = [at], [world.grid.center(*t) for t in tnt_tiles(world)]
    for b in out:                                    # grows while it is walked
        near = [t for t in left if math.dist(t, b) < CHAIN_REACH]
        out += near
        left = [t for t in left if t not in near]
    return out


def retreat(world: World, cost: np.ndarray, start: tuple[int, int],
            at: tuple[float, float], scale: float = 1.0) -> tuple[int, int] | None:
    """The nearest tile well out of reach of a bomb at `at`, else one just out of it, or None if
    he can't make it."""
    g = world.grid
    field = walk_field(world, cost, start)
    centers = blasts(world, at)
    run = RUN_TILES * float(world.stats.get("speed", 1.0))
    best = None
    for r, c in zip(*np.nonzero(field <= run), strict=True):
        if g.has(c, r, "door_open"):
            continue                                 # not into the next room
        away = min(math.dist(g.center(c, r), b) for b in centers)
        if away >= CLEAR_OF_BLAST * scale:
            key = (away < WELL_CLEAR * scale, field[r, c], int(c), int(r))
            best = min(best, key) if best else key
    return (best[2], best[3]) if best else None


def bomb_spot(world: World, cost: np.ndarray, target: tuple[int, int],
              start: tuple[int, int] | None = None) -> tuple[int, int] | None:
    """The nearest tile to bomb `target` from, that he can get to and away from; rather not one
    right beside a spiked rock."""
    g, p = world.grid, world.player
    field = walk_field(world, cost, start or g.tile_of(p.x, p.y))
    c0, r0 = target
    spiked = (g.types == GRID_ROCK_SPIKED) & (g.classes[..., CH["rock"]] > 0)

    def beside(c: int, r: int) -> int:
        return sum(g.inside(x, y) and bool(spiked[y, x])
                   for x, y in ((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)))

    near = sorted((field[r, c] + SPIKED_COST * beside(c, r), c, r)
                  for c in range(c0 - 1, c0 + 2) for r in range(r0 - 1, r0 + 2)
                  if g.inside(c, r) and field[r, c] < INF and not g.has(c, r, "door_open"))
    return next(((c, r) for _, c, r in near
                 if math.dist(g.center(c, r), g.center(*target)) <= BREAK_REACH
                 and retreat(world, cost, (c, r), g.center(c, r))), None)


def plan_breach(world: World, cost: np.ndarray, goal: tuple[int, int],
                bombs: int) -> Breach | None:
    """How to open the way to `goal`: shoot a barrel if what it sets off leaves fewer rocks in
    the way (free), else bomb the first rock, or one that fills a gap. One at a time; None if
    nothing can help."""
    g, p = world.grid, world.player
    start = g.tile_of(p.x, p.y)
    rocks = np.isin(g.types, BREAKABLE) & (g.classes[..., CH["rock"]] > 0)
    through = avoid_spikes(g, cost).copy()
    through[rocks] = BREACH_COST

    def in_the_way(tile_cost, solid) -> list[tuple[int, int]] | None:
        # Not diagonally between two rocks: he doesn't fit, and neither would be in the way.
        path = astar(tile_cost, start, goal, corners=solid)
        return None if path is None else [t for t in path if solid[t[1], t[0]]]

    way = in_the_way(through, rocks)
    best = None
    for barrel, (walk, stand, shoot) in safe_shots(world, cost, start).items():
        centers = blasts(world, g.center(*barrel))
        opened, left = through.copy(), rocks.copy()
        for r, c in zip(*np.nonzero(rocks), strict=True):
            if min(math.dist(g.center(c, r), b) for b in centers) <= BREAK_REACH:
                opened[r, c], left[r, c] = COST_FLOOR, False
        for b in centers:
            c, r = g.tile_of(*b)
            opened[r, c] = COST_FLOOR
        # A longer way round is fine if a barrel opens it.
        after = in_the_way(opened, left)
        if after is not None and (way is None or len(after) < len(way)):
            key = (len(after), walk, stand, barrel, shoot)
            best = min(best, key) if best else key
    if best is not None:
        return Breach("tnt", *best[2:])
    if way is None:                                  # rocks aren't all that is in the way
        return _bridge(world, cost, start, goal) if bombs > 0 else None
    return _bomb(world, cost, start, way[0], bombs) if way else None


def _bomb(world, cost, start, rock, bombs) -> Breach | None:
    spot = bomb_spot(world, cost, rock, start) if bombs > 0 else None
    return Breach("bomb", spot, rock) if spot else None


def safe_shots(world: World, cost: np.ndarray, start: tuple[int, int],
               clear: float = CLEAR_OF_BLAST,
               ) -> dict[tuple[int, int], tuple[float, tuple[int, int], int]]:
    """Barrels he can shoot from out of reach of all they set off: (walk, from where, shot)."""
    g = world.grid
    barrels = tnt_tiles(world)
    if not barrels:
        return {}
    field = walk_field(world, cost, start)
    solid = np.isfinite(cost) & (cost < COST_SHOOTABLE)
    pits = g.classes[..., CH["pit"]] > 0             # shots fly over them
    out = {}
    for c0, r0 in barrels:
        centers = blasts(world, g.center(c0, r0))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for n in range(1, TNT_SHOT_TILES + 1):
                c, r = c0 + n * dx, r0 + n * dy
                if not g.inside(c, r) or not (solid[r, c] or pits[r, c]):
                    break
                if (n >= TNT_STANDOFF and field[r, c] < INF
                        and min(math.dist(g.center(c, r), b) for b in centers) >= clear):
                    key = (field[r, c], (c, r), direction_to_shoot(-dx, -dy))
                    out[c0, r0] = min(out.get((c0, r0), key), key)
    return out


def fire_shots(world: World, cost: np.ndarray, start: tuple[int, int],
               fire: tuple[int, int]) -> list[tuple[float, tuple[int, int], int]]:
    """Where he can shoot the fireplace on `fire` from without touching it, nearest first:
    (walk, from where, shot)."""
    g, (c0, r0), out = world.grid, fire, []
    field = walk_field(world, cost, start)
    solid = np.isfinite(cost) & (cost < COST_SHOOTABLE)
    pits = g.classes[..., CH["pit"]] > 0             # shots fly over them
    fx, fy = next(((f.x, f.y) for f in world.fires if g.tile_of(f.x, f.y) == fire), g.center(*fire))
    ox, oy = abs(fx - g.center(*fire)[0]), abs(fy - g.center(*fire)[1])
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if (oy if dx else ox) > FIRE_OFF:
            continue                                 # a pushed one: shots along the tiles miss
        for n in range(1, FIRE_SHOT_TILES + 1):
            c, r = c0 + n * dx, r0 + n * dy
            if not g.inside(c, r) or not (solid[r, c] or pits[r, c]):
                break
            if n > 1 and field[r, c] < INF:
                out.append((field[r, c], (c, r), direction_to_shoot(-dx, -dy)))
    return sorted(out)


def bridged(world: World, stand: tuple[int, int]) -> list[tuple[int, int]]:
    """Pits that a bomb on `stand` fills: a rock it breaks falls into the gap right behind it.
    Seen 2 out of 2 times; never (0 of 9) into a gap that wasn't straight behind the rock. A
    spiked rock fills it too, but with spikes (`spiked_bridges`)."""
    g, (c, r), out = world.grid, stand, []
    for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        rock, pit = (c + dc, r + dr), (c + 2 * dc, r + 2 * dr)
        if (g.inside(*pit) and g.has(*pit, "pit") and g.has(*rock, "rock")
                and g.types[rock[1], rock[0]] in BREAKABLE):
            out.append(pit)
    return out


def spiked_bridges(world: World, stand: tuple[int, int]) -> list[tuple[int, int]]:
    """Those of `bridged` that cost a heart to cross."""
    g, (c, r) = world.grid, stand
    return [(x, y) for x, y in bridged(world, stand)
            if g.types[(y + r) // 2, (x + c) // 2] == GRID_ROCK_SPIKED]


def _bridge(world: World, cost: np.ndarray, start: tuple[int, int],
            goal: tuple[int, int]) -> Breach | None:
    """The nearest place for one bomb that fills a gap on the way to `goal`, without spikes on
    the bridge if there is a choice."""
    g = world.grid
    field, best = walk_field(world, cost, start), None
    for rock in standing(world):
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            c, r = stand = rock[0] - dc, rock[1] - dr
            if (not g.inside(c, r) or field[r, c] == INF or g.has(c, r, "door_open")
                    or (rock[0] + dc, rock[1] + dr) not in bridged(world, stand)):
                continue
            opened, at = avoid_spikes(g, cost).copy(), g.center(c, r)
            for x, y in [*bridged(world, stand), *(t for t in standing(world) if any(
                    math.dist(g.center(*t), b) <= BREAK_REACH for b in blasts(world, at)))]:
                opened[y, x] = COST_FLOOR
            if (astar(opened, start, goal) is not None
                    and retreat(world, cost, stand, at) is not None):
                key = ((c + 2 * dc, r + 2 * dr) in spiked_bridges(world, stand), field[r, c],
                       stand, rock)
                best = min(best, key) if best else key
    return Breach("bomb", *best[2:]) if best else None


def own_bombs(world: World) -> list[dict]:
    """The player's own bombs in the room."""
    return [b for b in world.raw.get("bombs", []) if b.get("spawner") == 1]


assert BREAK_REACH > S.TILE * math.sqrt(2)
