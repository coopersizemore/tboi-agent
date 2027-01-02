"""World model for the scripted tiers: raw `obs` messages -> convenient objects.

The mid and high levels work from raw game state (world units), not the
encoded policy input, so schema changes don't ripple into them (SPEC §2.1).
Velocities here are the game's raw `Velocity`. The player moves 2 x Velocity per
update and NPCs and projectiles 1 x; `physics.step_disp` (used by the frozen
scripted fighter) assumes 2 x for everything.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, replace

import numpy as np

from agent.spikes import SpikeClock
from bridge import schema as S
from bridge import tracks
from bridge.encode import CH, ENTITY_FIREPLACE, GRID_SPIKES_ONOFF, classify_grid

# GridEntityType / RoomType / PickupVariant values from enums.lua.
GRID_PIT, SPIKED_BRIDGE = 7, 3    # state of a pit that a spiked rock fell into: a full heart per
#                               crossing (3 of 3, 12-24); other rocks leave state 2, harmless
GRID_LOCK = 11                # key block
GRID_TRAPDOOR = 17
GRID_STAIRS = 18              # hatch to a crawl space
GRID_PRESSURE_PLATE = 20
GRID_POOP, GRID_ROCK_SPIKED = 14, 25
POOP_RED = 1                  # GridPoopVariant (REPENTOGON's enums; the API's GetVariant)
PLATE_PRESSED = 3
ROOM_DEFAULT, ROOM_SHOP, ROOM_TREASURE, ROOM_BOSS, ROOM_MINIBOSS = 1, 2, 4, 5, 6
ROOM_ERROR, ROOM_ARCADE, ROOM_CURSE, ROOM_CHALLENGE, ROOM_LIBRARY = 3, 9, 10, 11, 12
ROOM_SACRIFICE, ROOM_CRAWLSPACE, ROOM_BOSSRUSH = 13, 16, 17
ROOM_BEDROOM, ROOM_DIRTY_BEDROOM, ROOM_VAULT, ROOM_DICE, ROOM_BLACK_MARKET = 18, 19, 20, 21, 22
BEDROOMS = frozenset({ROOM_BEDROOM, ROOM_DIRTY_BEDROOM})
ROOM_SECRET, ROOM_SUPERSECRET, ROOM_ULTRASECRET = 7, 8, 29
ROOM_DEVIL, ROOM_ANGEL, ROOM_PLANETARIUM = 14, 15, 24
LAST_TREASURE_STAGE = 6      # the Womb and below have no treasure room and no shop
SECRET_TYPES = frozenset({ROOM_SECRET, ROOM_SUPERSECRET, ROOM_ULTRASECRET})
PICKUP_HEART, PICKUP_COIN, PICKUP_KEY, PICKUP_BOMB = 10, 20, 30, 40
PICKUP_PILL, PICKUP_LIL_BATTERY, PICKUP_COLLECTIBLE, PICKUP_TAROTCARD = 70, 90, 100, 300
PICKUP_TRINKET, PICKUP_BED = 350, 380
CHEST_BROWN, CHEST_STONE, CHEST_SPIKED, CHEST_ETERNAL, CHEST_MIMIC = 50, 51, 52, 53, 54
CHEST_OLD, CHEST_WOODEN, CHEST_MEGA, CHEST_GOLDEN, CHEST_RED = 55, 56, 57, 60, 360
CHESTS = frozenset({*range(50, 59), 60, 340, 360, 390})      # sub 0: opened
BIG_CHEST = 340                # after a last boss: touching it ends the run or leads on. Sub 0
CHEST_ONLY_STAGE = 10          # from here on there is no way down beside the big chest
MEGA_SATAN_IDX = -7            # GridRooms.ROOM_MEGA_SATAN_IDX (enums.lua): that door is left alone
TROLL_BOMBS = frozenset({3, 5, 6})                           # BombSubType, as a pickup
UNLIMITED = 99                # keys or bombs with a golden one: free for the whole floor
RED_HEART_SUBTYPES = frozenset({1, 2, 5, 9})   # full, half, double, scared

# DoorSlot % 4 -> outward direction (dx, dy): LEFT, UP, RIGHT, DOWN.
DOOR_DIRS = ((-1, 0), (0, -1), (1, 0), (0, 1))

PLAYER_TYPE = 1
LASTING_FIRES = frozenset({2, 3})       # EntityFireplace variants, blue and purple: no tear ever
#                               hurt one (0 of 29 hits logged); a bomb puts them out
BOMB_NORMAL = 0               # BombVariant of the player's own bombs

LEVEL_W = 13                  # the level map is 13 x 13 cells, numbered row by row
# RoomShape -> the map cells (x, y) it covers, from the top left of its bounding box. The L
# shapes leave out the corner they are named after.
SHAPE_CELLS = {
    1: ((0, 0),), 2: ((0, 0),), 3: ((0, 0),),                 # 1x1, closets IH and IV
    4: ((0, 0), (0, 1)), 5: ((0, 0), (0, 1)),                 # 1x2, IIV
    6: ((0, 0), (1, 0)), 7: ((0, 0), (1, 0)),                 # 2x1, IIH
    8: ((0, 0), (1, 0), (0, 1), (1, 1)),
    9: ((1, 0), (0, 1), (1, 1)), 10: ((0, 0), (0, 1), (1, 1)),
    11: ((0, 0), (1, 0), (1, 1)), 12: ((0, 0), (1, 0), (0, 1)),
}

# The L shapes' grid is that of a 2x2 room (28 x 16). The corner that isn't there is plain floor
# in it, behind the walls: (rows, columns), the same in all 665 logged L rooms.
VOID = {9: (slice(0, 7), slice(0, 13)), 10: (slice(0, 7), slice(15, 28)),
        11: (slice(9, 16), slice(0, 13)), 12: (slice(9, 16), slice(15, 28))}

# Slot, blood donation and fortune telling machines: a blast wrecks them and sends them sliding,
# and the mod reports the wreck like a working one. Bumping into one moves it 9.3 units at most
# and it goes back; 110 of 111 that were blown up slid 12 or more (r1 and r2's logs).
WRECKABLE = frozenset({1, 2, 3})
WRECK_SLIDE = 10.5
MACHINE_STEP = 120.0          # farther than this between two looks: another machine


CURSE_BLIND = 64              # LevelCurse: pedestals show "?" instead of the item
COLLECTIBLE_NULL = 0          # `Pickup.sub` of an empty pedestal
HIDDEN = -1                   # `Pickup.sub` of an item he can't see


def keys_held(stats: dict) -> int:
    return UNLIMITED if stats.get("golden_key") else int(stats.get("keys", 0))


def bombs_held(stats: dict) -> int:
    return UNLIMITED if stats.get("golden_bomb") else int(stats.get("bombs", 0))


def _hidden(p: dict, blind: bool) -> bool:
    """Is this pedestal a "?" to the player? The logged data always has the real id. Empty ones
    look empty. `blind` (mod 0.4+): the sprite is the question mark, which some treasure rooms
    show without the curse. `touched`: he held it before (an active he swapped out)."""
    return (p["var"] == PICKUP_COLLECTIBLE and bool(p.get("sub"))
            and (bool(p.get("blind")) or blind and not p.get("touched")))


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
    target_idx: int = -1  # level map cell of the room behind it
    from_secret: bool = False     # he is in a secret room, looking at its walls

    @property
    def hidden(self) -> bool:
        """A secret room's wall that hasn't been blown open, from either side. The mod reports
        it, a player can't see it: nothing may be decided from it (the user's rule, TASKS D4)."""
        return (self.from_secret or self.target_type in SECRET_TYPES) and not self.open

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
    pill_effect: int | None = None    # a pill whose color has been identified
    group: int = 0        # OptionsPickupIndex: taking one removes the others of its group
    touched: bool = False # a pedestal he took from before: his old active lies there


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
    # (h, w) int: GridPoopVariant of the poop on a tile (mod 0.4.2+); -1 where unknown.
    poop: np.ndarray = None
    # (h, w) bool: outside the room, the missing corner of an L shape.
    void: np.ndarray = None

    def __post_init__(self) -> None:
        if self.void is None:
            self.void = np.zeros(self.types.shape, bool)
        if self.poop is None:
            self.poop = np.full(self.types.shape, -1, np.int32)
        if self.spikes is None:
            self.spikes = self.spike_tiles()

    def spike_tiles(self) -> np.ndarray:
        """(h, w) bool: spikes, on/off ones included, and bridges made of a spiked rock."""
        return ((self.classes[..., CH["spikes"]] > 0)
                | (self.types == GRID_PIT) & (self.states == SPIKED_BRIDGE))

    def prickly_tiles(self) -> np.ndarray:
        """(h, w) bool: obstacles that hurt to touch, spiked rocks and red poop (standing or
        not). Poop of unknown kind (older mod) counts as red."""
        poop = (self.types == GRID_POOP) & ((self.poop == POOP_RED) | (self.poop < 0))
        return (self.types == GRID_ROCK_SPIKED) | poop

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
        if not self.inside(col, row) or self.void[row, col]:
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
    poop = np.full(w * h, -1, np.int32)
    for entry in filter(None, g.get("poop", "").split(",")):
        tile, variant = entry.split(":")
        poop[int(tile)] = int(variant)
    void = np.zeros((h, w), bool)
    if int(room.get("shape", 1)) in VOID and (w, h) == (28, 16):
        void[VOID[int(room["shape"])]] = True
    return Grid(w=w, h=h, g0_x=float(room["g0_x"]), g0_y=float(room["g0_y"]),
                types=types, states=states, classes=classes, poop=poop.reshape(h, w),
                void=void)


@dataclass(frozen=True)
class Machine:
    var: int
    home: tuple[float, float]     # where he first saw it
    at: tuple[float, float]
    wrecked: bool = False


@dataclass
class RoomMemory:
    list_idx: int
    type: int
    visited: bool = False
    clear: bool = False
    # door slot -> (target list index, target room type)
    doors: dict[int, tuple[int, int]] = field(default_factory=dict)
    locked: set[int] = field(default_factory=set)   # door slots that need a key
    # The room as it was when last seen (a World with its grid, pickups, machines and
    # rocks), for going back to it. None until visited.
    view: World | None = None
    shape: int = 1
    origin: tuple[int, int] | None = None    # map cell of its bounding box's top left
    entries: set[tuple[int, int]] = field(default_factory=set)   # map cells doors lead to
    machines: tuple[Machine, ...] = ()       # machines and beggars, in the order last reported

    @property
    def cells(self) -> list[tuple[int, int]]:
        """Map cells it is known to cover; for a room only seen through a door, that one."""
        if self.visited and self.origin is not None:
            ox, oy = self.origin
            return [(ox + x, oy + y) for x, y in SHAPE_CELLS.get(self.shape, ((0, 0),))]
        return sorted(self.entries)


@dataclass
class FloorMap:
    """What the bot has learned about the current floor from the rooms and doors it has
    seen, and what it left in them (S7). Secret rooms only once their wall is open."""

    stage: int = 0
    rooms: dict[int, RoomMemory] = field(default_factory=dict)
    opened: set[tuple[int, int]] = field(default_factory=set)    # (room, secret room next to
    #                                                              it) with that wall seen open
    ways: set[tuple[int, int]] = field(default_factory=set)      # (secret room, room next to it)
    #                                                              with the wall between them open

    def copy(self) -> FloorMap:
        """As it is now; later changes don't touch it (views are never edited)."""
        rooms = {k: replace(r, doors=dict(r.doors), locked=set(r.locked),
                            entries=set(r.entries)) for k, r in self.rooms.items()}
        return FloorMap(self.stage, rooms, set(self.opened), set(self.ways))

    def reset(self, stage: int) -> None:
        self.stage = stage
        self.rooms.clear()
        self.opened.clear()
        self.ways.clear()

    def note_room(self, list_idx: int, room_type: int, clear: bool, doors: list[Door]) -> None:
        r = self.rooms.setdefault(list_idx, RoomMemory(list_idx, room_type))
        r.type, r.visited, r.clear = room_type, True, clear
        # Each wall for itself: a secret room opened from one side stays shut on the others.
        self.opened |= {(list_idx, d.target_list) for d in doors
                        if d.target_type in SECRET_TYPES and d.open}
        self.ways |= {(list_idx, d.target_list) for d in doors if d.from_secret and d.open}
        doors = [d for d in doors if not d.hidden
                 or (list_idx, d.target_list) in self.opened | self.ways
                 or (d.target_list, list_idx) in self.ways]
        r.doors = {d.slot: (d.target_list, d.target_type) for d in doors if d.target_list >= 0}
        r.locked = {d.slot for d in doors if d.locked}
        for d in doors:
            if d.target_list < 0:
                continue
            t = self.rooms.setdefault(d.target_list, RoomMemory(d.target_list, d.target_type))
            if not t.visited:                    # a devil room's door calls the boss room type 1
                t.type, t.clear = d.target_type, d.target_clear

    def note_view(self, world: World) -> None:
        """Remember what the current room looks like (called every step: keep it cheap)."""
        r = self.rooms[world.room_id]
        r.view = world.snapshot()
        r.shape = int(world.room.get("shape", 1))
        if r.origin is None:
            r.origin = _origin(world)
        if r.origin is None:
            return
        for d in world.doors:
            if d.target_list in self.rooms and d.target_list >= 0 and d.idx is not None:
                (cx, cy), (dx, dy) = door_cell(world.grid, d), d.direction
                self.rooms[d.target_list].entries.add(
                    (r.origin[0] + cx + dx, r.origin[1] + cy + dy))

    def neighbors(self, list_idx: int) -> list[tuple[int, int]]:
        """[(slot, neighbor list index)] for a visited room."""
        r = self.rooms.get(list_idx)
        return [(slot, t) for slot, (t, _) in r.doors.items()] if r else []


def door_cell(grid: Grid, door: Door) -> tuple[int, int]:
    """Which cell of the room (from the bounding box's top left) a door belongs to."""
    row, col = divmod(door.idx, grid.w)
    dx, dy = door.direction
    return (min(max(col - dx - 1, 0) // 13, (grid.w - 2) // 13 - 1),
            min(max(row - dy - 1, 0) // 7, (grid.h - 2) // 7 - 1))


def _origin(world: World) -> tuple[int, int] | None:
    """The map cell of the room's top left corner; None off the map (`goto` rooms, deals).

    Mod 0.4+ sends it. Before that the room index of a big room could be any of its cells,
    so the doors vote: each leads to a known cell next to a known part of the room."""
    room = world.room
    idx = int(room.get("grid_idx", -1) if "grid_idx" in room else room.get("idx", -1))
    if idx < 0 or idx >= LEVEL_W * LEVEL_W:
        return None
    y, x = divmod(idx, LEVEL_W)
    cells = SHAPE_CELLS.get(int(room.get("shape", 1)), ((0, 0),))
    if "grid_idx" in room or len(cells) == 1:
        return x, y
    votes: dict[tuple[int, int], int] = {}
    for d in world.doors:
        if d.hidden or d.target_idx < 0:
            continue
        (cx, cy), (dx, dy) = door_cell(world.grid, d), d.direction
        ty, tx = divmod(d.target_idx, LEVEL_W)
        o = (tx - dx - cx, ty - dy - cy)
        if 0 <= x - o[0] <= max(c for c, _ in cells) and 0 <= y - o[1] <= max(c for _, c in cells):
            votes[o] = votes.get(o, 0) + 1
    return max(votes, key=votes.get) if votes else None


class World:
    """Current snapshot plus memory that persists across steps (grid, floor map)."""

    def __init__(self) -> None:
        self.grid: Grid | None = None
        self.grid_room: int | None = None
        self.spike_clock: SpikeClock | None = None   # rooms with on/off spikes only
        self.floor = FloorMap()
        self.raw: dict = {}
        # What he holds (mod 0.4.2+, sent when it changes): collectible id -> count, and
        # trinket ids, swallowed ones included. None: not reported.
        self.items: dict[int, int] | None = None
        self.trinkets: frozenset[int] | None = None
        self.wrecked: frozenset[int] = frozenset()      # which of raw["slots"] are wrecks
        self.kills = 0                # enemies that died here since he came in
        self._alive: tuple[int, int] | None = None      # room, active enemies last step
        # (room, the floor map before he came in): this room's, and the one he was in before
        self._entry: tuple[int, FloorMap] | None = None
        self._left: tuple[int, FloorMap] | None = None

    def reset(self) -> None:
        self.grid = None
        self.grid_room = None
        self.spike_clock = None
        self.floor = FloorMap()
        self.kills, self._alive = 0, None
        self.items, self.trinkets = None, None
        self._entry = self._left = None

    def rewind(self, room: int) -> None:
        """Glowing Hourglass took back `room` and put him here: the floor is as before he
        went in there."""
        if self._left is None or self._left[0] != room:
            return
        self.floor = self._left[1].copy()
        self._note()

    def _note(self) -> None:
        self.floor.note_room(self.room_id, self.room_type, self.room_clear, self.doors)
        self._note_machines()
        if self.grid_ok:
            self.floor.note_view(self)

    def update(self, raw: dict) -> None:
        self.raw = raw
        self._note_held(raw.get("held"))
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
            self._entry = self._left = None
        if self._entry is None or self._entry[0] != self.room_id:
            self._left, self._entry = self._entry, (self.room_id, self.floor.copy())
        self._note()
        self._count_kills()

    def _note_machines(self) -> None:
        """Follow each machine from where it stood at first: one that has slid is a wreck."""
        mem, slots = self.floor.rooms[self.room_id], self.raw.get("slots") or []
        pairs = sorted((math.dist(m.at, (s["x"], s["y"])), i, j)
                       for i, m in enumerate(mem.machines) for j, s in enumerate(slots)
                       if m.var == s.get("var"))
        was: dict[int, Machine] = {}
        taken: set[int] = set()
        for d, i, j in pairs:
            if d <= MACHINE_STEP and i not in taken and j not in was:
                was[j] = mem.machines[i]
                taken.add(i)
        now = []
        for j, s in enumerate(slots):
            var, at = s.get("var"), (s["x"], s["y"])
            m = was.get(j) or Machine(var, at, at)
            now.append(Machine(var, m.home, at, m.wrecked or (
                var in WRECKABLE and math.dist(m.home, at) > WRECK_SLIDE)))
        mem.machines = tuple(now)
        self.wrecked = frozenset(j for j, m in enumerate(now) if m.wrecked)

    def _note_held(self, held: dict | None) -> None:
        if held is None:
            return
        pairs = (entry.split(":") for entry in held["items"].split(",") if entry)
        self.items = {int(i): int(n) for i, n in pairs}
        self.trinkets = frozenset(int(t) for t in held["trinkets"].split(",") if t)

    def _count_kills(self) -> None:
        """Every drop in the number of enemies is that many kills. One that splits or spawns
        others as it dies is missed: too few rather than too many."""
        now = (self.room_id, sum(e.active for e in self.enemies))
        if self._alive is None or self._alive[0] != now[0]:
            self.kills = 0
        else:
            self.kills += max(0, self._alive[1] - now[1])
        self._alive = now

    def snapshot(self) -> World:
        """This room as it is now, for the floor memory: shares the raw observation and grid,
        which are replaced and never edited (except the spike mask, kept as it was)."""
        out = copy.copy(self)
        out.floor = FloorMap(self.floor.stage)
        out._entry = out._left = None             # or every view would keep older floors
        if self.spike_clock is not None:
            out.grid = copy.copy(self.grid)
        return out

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
        g.spikes = g.spike_tiles() & ~self.spike_clock.floor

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
        """In a challenge room the game still says "clear" for a second or two after the loot was
        taken, with the doors shut and the first wave on its way."""
        return bool(self.room.get("clear")) and not self.ambush

    @property
    def ambush(self) -> bool:
        """Waves are coming: a challenge room or boss rush."""
        return bool(self.room.get("ambush"))

    @property
    def stage(self) -> int:
        return int(self.room.get("stage", 0))

    @property
    def lights(self) -> list[tuple[float, float]]:
        """Beams of light up to the Cathedral (mod 0.4.1)."""
        return [(e["x"], e["y"]) for e in self.raw.get("lights") or ()]

    @property
    def big_chest(self):
        """The big chest, if it is the way on from this room; else None. From the Cathedral and
        Sheol on it always is: a hole in the floor beside it is the Void portal (out of scope)."""
        if not self.room_clear:
            return None
        chest = next((pk for pk in self.pickups if pk.var == BIG_CHEST), None)
        if chest is None or self.stage >= CHEST_ONLY_STAGE:
            return chest
        leads_on = self.lights or self.grid.tiles_of_type(GRID_TRAPDOOR)
        return None if leads_on else chest

    @property
    def photo(self) -> str:
        """The photo he holds: "polaroid", "negative", or "" (none, or a mod before 0.4.1)."""
        p = self.raw.get("player", {})
        return next((k for k in ("polaroid", "negative") if p.get(k)), "")

    @property
    def grid_ok(self) -> bool:
        return self.grid is not None and self.grid_room == self.room_id

    @property
    def doors(self) -> list[Door]:
        """A miniboss room's door looks like any other, so until he has been there it leads to a
        normal room as far as he knows."""
        inside = self.room_type in SECRET_TYPES
        return [Door(slot=d["slot"], idx=d["idx"], open=bool(d.get("open")),
                     locked=bool(d.get("locked")), from_secret=inside,
                     target_type=(ROOM_DEFAULT if d.get("target_type") == ROOM_MINIBOSS
                                  and not d.get("target_visited") else d.get("target_type", 0)),
                     target_list=d.get("target_list", -1),
                     target_clear=bool(d.get("target_clear")),
                     target_visited=int(d.get("target_visited", 0)),
                     target_idx=int(d.get("target_idx", -1)))
                for d in self.room.get("doors", [])
                # Mega Satan is out of scope, and his room must not pass for the floor's boss room.
                if d.get("target_idx") != MEGA_SATAN_IDX]

    # ----------------------------------------------------------------- entities

    @property
    def player(self) -> Body:
        p = self.raw["player"]
        return Body(p["x"], p["y"], p["vx"], p["vy"], p.get("size", 10))

    @property
    def stats(self) -> dict:
        return self.raw["player"]

    @property
    def can_press(self) -> bool:
        """Does the mod take button presses? (0.4+, which also sends `can_red`.)"""
        return "can_red" in self.raw.get("player", {})

    @property
    def enemies(self) -> list[Enemy]:
        """Every NPC but fires and those on his side for good (My Shadow's chargers, Friendly
        Ball). A charm that wears off leaves an enemy that still has to die, so it stays in."""
        out, npcs = [], self.raw.get("npcs", [])
        shield = tracks.shielding(npcs)              # a Bishop: the game calls the rest hurtable
        for n in npcs:
            if (n.get("type") == ENTITY_FIREPLACE
                    or int(n.get("eflags", 0)) & S.ENTITY_FLAG_FRIENDLY):
                continue
            out.append(Enemy(n["x"], n["y"], n["vx"], n["vy"], n["size"], type=n["type"],
                             var=n.get("var", 0), hp=n.get("hp", 0), max_hp=n.get("max_hp", 0),
                             active=bool(n.get("active")), vulnerable=(bool(n.get("vuln", True))
                                         and not (shield and n["type"] not in S.SHIELDING_ENEMIES)),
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
    def lasting_fires(self) -> list[Body]:
        """Those of `fires` that tears don't put out."""
        return [Body(n["x"], n["y"], 0, 0, n["size"]) for n in self.raw.get("npcs", [])
                if n.get("type") == ENTITY_FIREPLACE and n.get("coll", 0) != 0
                and n.get("var") in LASTING_FIRES]

    @property
    def slots(self) -> list[Body]:
        """Machines and beggars: solid, and some (blood donation) cost health on contact."""
        return [Body(sl["x"], sl["y"], 0, 0, sl.get("size", 13)) for sl in self.raw.get("slots", [])
                if sl.get("coll", 1) != 0]

    @property
    def machines(self) -> list[dict]:
        """The machines and beggars that still work, as the mod reports them."""
        return [s for j, s in enumerate(self.raw.get("slots") or []) if j not in self.wrecked]

    @property
    def projectiles(self) -> list[Body]:
        return [Body(p["x"], p["y"], p["vx"], p["vy"], p["size"])
                for p in self.raw.get("projectiles", [])]

    @property
    def pickups(self) -> list[Pickup]:
        """An item shown as "?" comes as HIDDEN: nothing may be decided from its real id."""
        blind = bool(int(self.room.get("curses", 0)) & CURSE_BLIND)
        return [Pickup(p["x"], p["y"], p["var"], HIDDEN if _hidden(p, blind) else p.get("sub", 0),
                       p.get("price", 0),
                       int(p.get("wait") or 0), p.get("pill_effect"),
                       int(p.get("options") or 0), bool(p.get("touched")))
                for p in self.raw.get("pickups", [])]
