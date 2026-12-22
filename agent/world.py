"""World model for the scripted tiers: raw `obs` messages -> convenient objects.

The mid and high levels work from raw game state (world units), not the
encoded policy input, so schema changes don't ripple into them (SPEC §2.1).
Velocities here are the game's raw `Velocity`. The player moves 2 x Velocity per
update and NPCs and projectiles 1 x; `physics.step_disp` (used by the frozen
scripted fighter) assumes 2 x for everything.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from agent.spikes import SpikeClock
from bridge import schema as S
from bridge.encode import CH, ENTITY_FIREPLACE, GRID_SPIKES_ONOFF, classify_grid

# GridEntityType / RoomType / PickupVariant values from enums.lua.
GRID_TRAPDOOR = 17
GRID_PRESSURE_PLATE = 20
PLATE_PRESSED = 3
ROOM_DEFAULT, ROOM_SHOP, ROOM_TREASURE, ROOM_BOSS, ROOM_MINIBOSS = 1, 2, 4, 5, 6
ROOM_CURSE, ROOM_SACRIFICE = 10, 13
PICKUP_HEART, PICKUP_COIN, PICKUP_KEY, PICKUP_BOMB = 10, 20, 30, 40
PICKUP_PILL, PICKUP_LIL_BATTERY, PICKUP_COLLECTIBLE, PICKUP_TAROTCARD = 70, 90, 100, 300
PICKUP_TRINKET = 350
RED_HEART_SUBTYPES = frozenset({1, 2, 5, 9})   # full, half, double, scared

# DoorSlot % 4 -> outward direction (dx, dy): LEFT, UP, RIGHT, DOWN.
DOOR_DIRS = ((-1, 0), (0, -1), (1, 0), (0, 1))

PLAYER_TYPE = 1


@dataclass
class Body:
    x: float
    y: float
    vx: float
    vy: float
    r: float

    def dist(self, x: float, y: float) -> float:
        return math.hypot(self.x - x, self.y - y)


@dataclass
class Enemy(Body):
    type: int
    var: int
    hp: float
    max_hp: float
    active: bool
    vulnerable: bool
    boss: bool
    flying: bool
    tangible: bool


@dataclass
class Door:
    slot: int
    idx: int              # grid index of the door tile
    open: bool
    locked: bool
    target_type: int
    target_list: int      # stable id (ListIndex) of the room behind it
    target_clear: bool
    target_visited: int

    @property
    def direction(self) -> tuple[int, int]:
        return DOOR_DIRS[self.slot % 4]


@dataclass
class Pickup:
    x: float
    y: float
    var: int
    sub: int
    price: int
    wait: int = 0         # frames until it can be picked up (fresh pedestals start at 20)


@dataclass
class Grid:
    w: int
    h: int
    g0_x: float
    g0_y: float
    types: np.ndarray     # (h, w) GridEntityType
    states: np.ndarray
    classes: np.ndarray   # (h, w, C) one-hot tile channels (bridge.encode.CH)
    # (h, w) bool: spikes to keep off. Unlike the encoder's channel, on/off spikes
    # that are down for good don't count (World keeps this current).
    spikes: np.ndarray = None

    def __post_init__(self) -> None:
        if self.spikes is None:
            self.spikes = self.classes[..., CH["spikes"]] > 0

    def tile_of(self, x: float, y: float) -> tuple[int, int]:
        """(col, row) of the tile containing world point (x, y)."""
        return (math.floor((x - self.g0_x) / S.TILE + 0.5),
                math.floor((y - self.g0_y) / S.TILE + 0.5))

    def center(self, col: int, row: int) -> tuple[float, float]:
        return self.g0_x + col * S.TILE, self.g0_y + row * S.TILE

    def inside(self, col: int, row: int) -> bool:
        return 0 <= col < self.w and 0 <= row < self.h

    def has(self, col: int, row: int, channel: str) -> bool:
        return self.inside(col, row) and bool(self.classes[row, col, CH[channel]])

    def spiky(self, col: int, row: int) -> bool:
        return self.inside(col, row) and bool(self.spikes[row, col])

    def walkable(self, col: int, row: int, can_fly: bool = False) -> bool:
        """Can the player stand on this tile? (Open doors count; obstacles don't.)"""
        if not self.inside(col, row):
            return False
        c = self.classes[row, col]
        if c[CH["wall"]] or c[CH["rock"]] or c[CH["shootable"]] or c[CH["door_closed"]]:
            return False
        if c[CH["pit"]] and not can_fly:
            return False
        return True

    def tiles_of_type(self, grid_type: int) -> list[tuple[int, int]]:
        rows, cols = np.nonzero(self.types == grid_type)
        return list(zip(cols.tolist(), rows.tolist(), strict=True))


def parse_grid(room: dict) -> Grid | None:
    g = room.get("grid")
    if not g:
        return None
    w, h = int(room["w"]), int(room["h"])

    def arr(s: str) -> np.ndarray:
        return np.array([int(v) for v in s.split(",")], np.int32).reshape(h, w)

    types, states, colls = arr(g["types"]), arr(g["states"]), arr(g["colls"])
    classes = classify_grid(types, states, colls, room.get("doors", []))
    return Grid(w=w, h=h, g0_x=float(room["g0_x"]), g0_y=float(room["g0_y"]),
                types=types, states=states, classes=classes)


@dataclass
class RoomMemory:
    list_idx: int
    type: int
    visited: bool = False
    clear: bool = False
    # door slot -> (target list index, target room type)
    doors: dict[int, tuple[int, int]] = field(default_factory=dict)
    locked: set[int] = field(default_factory=set)   # door slots that need a key


@dataclass
class FloorMap:
    """What the bot has learned about the current floor from doors it has seen."""

    stage: int = 0
    rooms: dict[int, RoomMemory] = field(default_factory=dict)

    def reset(self, stage: int) -> None:
        self.stage = stage
        self.rooms.clear()

    def note_room(self, list_idx: int, room_type: int, clear: bool, doors: list[Door]) -> None:
        r = self.rooms.setdefault(list_idx, RoomMemory(list_idx, room_type))
        r.type, r.visited, r.clear = room_type, True, clear
        r.doors = {d.slot: (d.target_list, d.target_type) for d in doors if d.target_list >= 0}
        r.locked = {d.slot for d in doors if d.locked}
        for d in doors:
            if d.target_list < 0:
                continue
            t = self.rooms.setdefault(d.target_list, RoomMemory(d.target_list, d.target_type))
            t.type = d.target_type
            if not t.visited:
                t.clear = d.target_clear

    def neighbors(self, list_idx: int) -> list[tuple[int, int]]:
        """[(slot, neighbor list index)] for a visited room."""
        r = self.rooms.get(list_idx)
        return [(slot, t) for slot, (t, _) in r.doors.items()] if r else []


class World:
    """Current snapshot plus memory that persists across steps (grid, floor map)."""

    def __init__(self) -> None:
        self.grid: Grid | None = None
        self.grid_room: int | None = None
        self.spike_clock: SpikeClock | None = None   # rooms with on/off spikes only
        self.floor = FloorMap()
        self.raw: dict = {}

    def reset(self) -> None:
        self.grid = None
        self.grid_room = None
        self.spike_clock = None
        self.floor = FloorMap()

    def update(self, raw: dict) -> None:
        self.raw = raw
        room = raw.get("room", {})
        g = parse_grid(room)
        if g is not None:
            grid_room = room.get("list_idx", room.get("idx"))
            self._note_spikes(g, grid_room, int(raw.get("frame", 0)))
            self.grid, self.grid_room = g, grid_room
        self._tick_spikes(int(raw.get("frame", 0)))
        stage = int(room.get("stage", 0))
        if stage != self.floor.stage:
            self.floor.reset(stage)
        self.floor.note_room(self.room_id, self.room_type, self.room_clear, self.doors)

    def _note_spikes(self, g: Grid, grid_room: int | None, frame: int) -> None:
        """A new grid (sent on entry and whenever a tile changes): note the flips."""
        mask = g.types == GRID_SPIKES_ONOFF
        old = self.spike_clock
        if not mask.any():
            self.spike_clock = None
        elif (old is None or grid_room != self.grid_room or frame < old.now
              or not np.array_equal(old.mask, mask)):
            self.spike_clock = SpikeClock(mask, g.states, frame)
        else:
            old.update(g.states, frame)

    def _tick_spikes(self, frame: int) -> None:
        if self.spike_clock is None or self.grid is None:
            return
        g = self.grid
        plates = g.types == GRID_PRESSURE_PLATE
        done = bool(plates.any() and (g.states[plates] == PLATE_PRESSED).all())
        self.spike_clock.tick(frame, done)
        g.spikes = (g.classes[..., CH["spikes"]] > 0) & ~self.spike_clock.floor

    # ----------------------------------------------------------------- room

    @property
    def room(self) -> dict:
        return self.raw.get("room", {})

    @property
    def room_id(self) -> int:
        return int(self.room.get("list_idx", self.room.get("idx", -1)))

    @property
    def room_type(self) -> int:
        return int(self.room.get("type", ROOM_DEFAULT))

    @property
    def room_clear(self) -> bool:
        return bool(self.room.get("clear"))

    @property
    def stage(self) -> int:
        return int(self.room.get("stage", 0))

    @property
    def grid_ok(self) -> bool:
        return self.grid is not None and self.grid_room == self.room_id

    @property
    def doors(self) -> list[Door]:
        return [Door(slot=d["slot"], idx=d["idx"], open=bool(d.get("open")),
                     locked=bool(d.get("locked")), target_type=d.get("target_type", 0),
                     target_list=d.get("target_list", -1),
                     target_clear=bool(d.get("target_clear")),
                     target_visited=int(d.get("target_visited", 0)))
                for d in self.room.get("doors", [])]

    # ----------------------------------------------------------------- entities

    @property
    def player(self) -> Body:
        p = self.raw["player"]
        return Body(p["x"], p["y"], p["vx"], p["vy"], p.get("size", 10))

    @property
    def stats(self) -> dict:
        return self.raw["player"]

    @property
    def enemies(self) -> list[Enemy]:
        out = []
        for n in self.raw.get("npcs", []):
            if n.get("type") == ENTITY_FIREPLACE:
                continue
            out.append(Enemy(n["x"], n["y"], n["vx"], n["vy"], n["size"], type=n["type"],
                             var=n.get("var", 0), hp=n.get("hp", 0), max_hp=n.get("max_hp", 0),
                             active=bool(n.get("active")), vulnerable=bool(n.get("vuln", True)),
                             boss=bool(n.get("boss")), flying=bool(n.get("flying")),
                             tangible=n.get("coll", 1) != 0))
        return out

    @property
    def targets(self) -> list[Enemy]:
        """Enemies worth shooting at: active, tangible, vulnerable."""
        return [e for e in self.enemies if e.active and e.tangible and e.vulnerable]

    @property
    def threats(self) -> list[Enemy]:
        """Active, tangible enemies, hurtable or not right now: a closed Host, a
        shielded or invulnerable phase. The room still has a fight in it."""
        return [e for e in self.enemies if e.active and e.tangible]

    @property
    def fires(self) -> list[Body]:
        return [Body(n["x"], n["y"], 0, 0, n["size"]) for n in self.raw.get("npcs", [])
                if n.get("type") == ENTITY_FIREPLACE and n.get("coll", 0) != 0]

    @property
    def slots(self) -> list[Body]:
        """Machines and beggars: solid, and some (blood donation) cost health on contact."""
        return [Body(sl["x"], sl["y"], 0, 0, sl.get("size", 13)) for sl in self.raw.get("slots", [])
                if sl.get("coll", 1) != 0]

    @property
    def projectiles(self) -> list[Body]:
        return [Body(p["x"], p["y"], p["vx"], p["vy"], p["size"])
                for p in self.raw.get("projectiles", [])]

    @property
    def pickups(self) -> list[Pickup]:
        return [Pickup(p["x"], p["y"], p["var"], p.get("sub", 0), p.get("price", 0),
                       int(p.get("wait") or 0))
                for p in self.raw.get("pickups", [])]
