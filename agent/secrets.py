"""Where a secret room could be, worked out the way a player would (TASKS S9, D4).

Uses only the map cells of rooms the bot has been in or seen a door to, and the walls of
rooms it has been in. Never the mod's hidden doors: those only score the guesses
(tools/secret_eval.py).

Rules (research notes, from the wiki): a secret room fills an empty map cell that usually
touches three or four rooms, never the boss room or another secret room, and nothing stands
in front of the wall where its door would be.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from agent.world import (
    DOOR_DIRS,
    LEVEL_W,
    ROOM_ANGEL,
    ROOM_BOSS,
    ROOM_DEFAULT,
    ROOM_DEVIL,
    SECRET_TYPES,
    FloorMap,
    RoomMemory,
)
from bridge.encode import CH

# RoomShape of the narrow rooms -> directions (index into DOOR_DIRS) their doors can be in.
CLOSETS = {2: (0, 2), 7: (0, 2), 3: (1, 3), 5: (1, 3)}


@dataclass(frozen=True)
class Wall:
    room: int                   # list index of the room to stand in
    door: tuple[int, int]       # tile the hidden door would be on
    stand: tuple[int, int]      # tile inside it: where the bomb goes


@dataclass(frozen=True)
class Candidate:
    cell: tuple[int, int]
    touching: int               # known rooms' cells next to it
    walls: tuple[Wall, ...]     # where it can be bombed from
    boss: int = -1              # `supers`: map cells to the boss room


def wall_of(mem: RoomMemory, cell: tuple[int, int], direction: int) -> Wall | None:
    """The spot where a door from `mem`'s map cell `cell` towards `direction` would be; None
    if the room's shape has no door there or something is in the way."""
    if direction not in CLOSETS.get(mem.shape, (0, 1, 2, 3)):
        return None
    cx, cy = cell[0] - mem.origin[0], cell[1] - mem.origin[1]
    dx, dy = DOOR_DIRS[direction]
    col, row = 13 * cx + 7 + 6 * dx, 7 * cy + 4 + 3 * dy
    g = mem.view.grid
    if not g.walkable(col, row) or g.spiky(col, row) or not g.has(col + dx, row + dy, "wall"):
        # A hidden door is a door tile in the raw grid but looks like the wall around it.
        if not g.walkable(col, row) or g.spiky(col, row) or not _solid(g, col + dx, row + dy):
            return None
    return Wall(mem.list_idx, (col + dx, row + dy), (col, row))


def _solid(g, col: int, row: int) -> bool:
    return g.inside(col, row) and bool(g.classes[row, col, CH["door_closed"]])


def candidates(floor: FloorMap) -> list[Candidate]:
    """Every empty cell a secret room could be in, most rooms touching first."""
    owner: dict[tuple[int, int], RoomMemory] = {}
    for mem in floor.rooms.values():
        if mem.type in (ROOM_DEVIL, ROOM_ANGEL) or mem.visited and mem.origin is None:
            continue                                 # off the map: takes up no cell
        for c in mem.cells:
            if c not in owner or mem.visited:
                owner[c] = mem
    seen, out = set(), []
    for x0, y0 in list(owner):
        for dx0, dy0 in DOOR_DIRS:
            cell = (x0 + dx0, y0 + dy0)
            if (cell in seen or cell in owner
                    or not (0 <= cell[0] < LEVEL_W and 0 <= cell[1] < LEVEL_W)):
                continue
            seen.add(cell)
            cand = _candidate(owner, cell)
            if cand is not None:
                out.append(cand)
    return sorted(out, key=lambda c: (-c.touching, -len(c.walls), c.cell))


def supers(floor: FloorMap) -> list[Candidate]:
    """Cells a super secret room could be in, likeliest first.

    On 237 of 265 logged floors it touched one room only, always an ordinary one, and it mostly
    lay near the boss room: the first guess was right 49% of the time, the second 26%, the third 13%
    (the same on both halves of the floors). Empty until the boss room is known."""
    boss = [c for m in floor.rooms.values() if m.type == ROOM_BOSS for c in m.cells]
    if not boss:
        return []
    out = [replace(c, boss=min(abs(c.cell[0] - x) + abs(c.cell[1] - y) for x, y in boss))
           for c in candidates(floor)
           if c.touching == 1 and floor.rooms[c.walls[0].room].type == ROOM_DEFAULT]
    return sorted(out, key=lambda c: (c.boss, c.cell))


def _candidate(owner: dict, cell: tuple[int, int]) -> Candidate | None:
    n, walls = 0, []
    for i, (dx, dy) in enumerate(DOOR_DIRS):
        near = (cell[0] + dx, cell[1] + dy)
        mem = owner.get(near)
        if mem is None:
            continue
        if mem.type == ROOM_BOSS or mem.type in SECRET_TYPES:
            return None
        n += 1
        if not mem.visited or mem.view is None:
            continue
        wall = wall_of(mem, near, (i + 2) % 4)       # the wall facing back to `cell`
        if wall is None:
            return None                              # entrances are never obstructed
        walls.append(wall)
    return Candidate(cell, n, tuple(walls)) if walls else None
