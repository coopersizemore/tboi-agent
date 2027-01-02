"""Raw observation (JSON from mod/extract.lua) -> schema arrays (bridge/schema.py).

All normalization, slot assignment and sorting happens here, not in Lua, so one
encoder serves the live bridge, the demo logs and parity tests against the sim.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from bridge import pathing, tracks
from bridge import schema as S

# GridEntityType values (enums.lua). Rocks, metal blocks, key blocks, statues and
# pillars are recognized by collision class instead of type, so destroyed rocks
# (collision NONE) correctly read as passable.
GRID_TNT, GRID_POOP = 12, 14
GRID_SPIKES, GRID_SPIKES_ONOFF = 8, 9
SPIKE_DOWN = 1            # State of a retracted tile (docs/spikes.md "On/off spikes")
GRID_WALL, GRID_DOOR = 15, 16
GRID_PRESSURE_PLATE = 20
PLATE_PRESSED = 3

# GridCollisionClass (enums.lua).
COLL_NONE, COLL_PIT, COLL_OBJECT, COLL_SOLID, COLL_WALL, COLL_WALL_EXCEPT_PLAYER = range(6)

ENTITY_FIREPLACE = 33

CH = {name: i for i, name in enumerate(S.TILE_CHANNELS)}
V_PLAYER = S.PLAYER_VELOCITY_PER_UPDATE / S.TILE   # player Velocity -> tiles per update
V_ENTITY = S.ENTITY_VELOCITY_PER_UPDATE / S.TILE   # NPC/projectile Velocity -> tiles per update
PLAYER_TILE_DX = S.PLAYER_FEATURES.index("tile_dx")
PLAYER_TILE_DY = S.PLAYER_FEATURES.index("tile_dy")
PLAYER_PATH = [S.PLAYER_FEATURES.index(k) for k in ("path_dx", "path_dy", "path_dist", "path_none")]


@dataclass
class RoomGrid:
    """Full-room tile classes, (h, w, C) one-hot, plus geometry for world -> tile."""

    idx: int
    w: int
    h: int
    g0_x: float   # world position of grid index 0: the tile's center (M1: top-left = g0 + 20)
    g0_y: float
    classes: np.ndarray
    cycling: np.ndarray | None = None      # (h, w) retracting spikes
    down: np.ndarray | None = None         # ... that are down now

    def tile_of(self, x: float, y: float) -> tuple[int, int]:
        """(col, row) of the tile containing world point (x, y)."""
        return (math.floor((x - self.g0_x) / S.TILE + 0.5),
                math.floor((y - self.g0_y) / S.TILE + 0.5))


def classify_grid(types: np.ndarray, states: np.ndarray, colls: np.ndarray,
                  doors: list[dict]) -> np.ndarray:
    """One-hot tile channels for a full room grid. Inputs are (h, w) int arrays."""
    h, w = types.shape
    out = np.zeros((h, w, len(S.TILE_CHANNELS)), np.float32)

    is_door = types == GRID_DOOR
    wall = (~is_door) & ((types == GRID_WALL) | (colls == COLL_WALL)
                         | (colls == COLL_WALL_EXCEPT_PLAYER))
    out[..., CH["wall"]] = wall

    blocking = (colls == COLL_SOLID) | (colls == COLL_OBJECT)
    shootable = np.isin(types, (GRID_POOP, GRID_TNT)) & blocking
    out[..., CH["shootable"]] = shootable
    # Any other solid grid cell: rocks, blocks, statues, key blocks, pillars.
    out[..., CH["rock"]] = blocking & ~shootable & ~is_door & ~wall
    out[..., CH["pit"]] = (colls == COLL_PIT) & ~wall
    # On/off spikes count as spikes up (State 0) and down (1): what the policies trained on.
    # The encoder adds `spikes_down` and `spikes_flip` (v8); the room controller times its
    # crossings itself (agent/spikes.py).
    out[..., CH["spikes"]] = np.isin(types, (GRID_SPIKES, GRID_SPIKES_ONOFF))
    # Pressure plate State: 0 unpressed, 3 pressed (M1 recording).
    out[..., CH["plate"]] = (types == GRID_PRESSURE_PLATE) & (states != PLATE_PRESSED)

    for d in doors:
        idx = d.get("idx")
        if idx is None or not (0 <= idx < h * w):
            continue
        r, c = divmod(idx, w)
        out[r, c, :] = 0
        out[r, c, CH["door_open" if d.get("open") else "door_closed"]] = 1
    return out


def parse_grid(room: dict) -> RoomGrid | None:
    g = room.get("grid")
    if not g:
        return None
    w, h = int(room["w"]), int(room["h"])

    def arr(s: str) -> np.ndarray:
        a = np.array([int(v) for v in s.split(",")], np.int32) if s else np.zeros(0, np.int32)
        if a.size != w * h:
            raise ValueError(f"grid has {a.size} cells, expected {w}x{h}")
        return a.reshape(h, w)

    types, states = arr(g["types"]), arr(g["states"])
    classes = classify_grid(types, states, arr(g["colls"]), room.get("doors", []))
    cycling = types == GRID_SPIKES_ONOFF
    return RoomGrid(idx=int(room.get("idx", 0)), w=w, h=h,
                    g0_x=float(room["g0_x"]), g0_y=float(room["g0_y"]), classes=classes,
                    cycling=cycling, down=cycling & (states == SPIKE_DOWN))


def empty_obs() -> dict[str, np.ndarray]:
    return {k: np.zeros(shape, dtype) for k, (shape, dtype) in S.OBS_SPEC.items()}


@dataclass
class EncodeInfo:
    overflow: dict[str, int] = field(default_factory=dict)   # entries that didn't fit a slot
    truncated: dict[str, int] = field(default_factory=dict)  # dropped by the Lua caps
    grid_missing: bool = False


class Encoder:
    """Stateful: keeps the last room grid (the mod only sends it when it changes), and since
    v8 what the enemies and the retracting spikes were doing before (bridge/tracks.py)."""

    def __init__(self) -> None:
        self.grid: RoomGrid | None = None
        self.tracks = tracks.EnemyTracks()
        self.beams = tracks.BeamTracks()
        self.spikes = tracks.SpikeTimer()

    def reset(self) -> None:
        self.grid = None
        self.tracks.reset()
        self.beams.reset()
        self.spikes.reset()

    def encode(self, raw: dict, prev_action: tuple[int, int] = (0, 0)
               ) -> tuple[dict[str, np.ndarray], EncodeInfo]:
        info = EncodeInfo(truncated=dict(raw.get("truncated") or {}))
        room = raw.get("room", {})
        new_grid = parse_grid(room)
        if new_grid is not None:
            self.grid = new_grid
        elif self.grid is None or self.grid.idx != room.get("idx", self.grid.idx):
            info.grid_missing = True

        p = raw["player"]
        px, py = float(p["x"]), float(p["y"])
        pvx, pvy = float(p["vx"]), float(p["vy"])

        obs = empty_obs()
        obs["player"][:] = _player(p, prev_action)
        if self.grid is not None and not info.grid_missing:
            # Where the player sits inside its tile: the tile window snaps to
            # whole tiles, so without this the policy can't line up with gaps.
            c, r = self.grid.tile_of(px, py)
            obs["player"][PLAYER_TILE_DX] = (px - self.grid.g0_x) / S.TILE - c
            obs["player"][PLAYER_TILE_DY] = (py - self.grid.g0_y) / S.TILE - r
        obs["room"][:] = _room(room)
        obs["active_item"][...] = int(p.get("active") or 0)
        _enemies(raw.get("npcs", []), px, py, pvx, pvy, obs, info,
                 int(raw.get("frame", 0)), self.tracks.update(raw))
        _projectiles(raw.get("projectiles", []), px, py, pvx, pvy, obs, info)
        _hazards(raw.get("creep", []), raw.get("lasers", []), raw.get("bombs", []),
                 px, py, obs, info, raw.get("effects", []), self.beams.update(raw))
        obs["player"][PLAYER_PATH] = (0.0, 0.0, 1.0, 1.0)     # no grid: nothing reachable
        if self.grid is not None and not info.grid_missing:
            classes = _room_classes(self.grid, raw.get("npcs", []), raw.get("slots", []))
            g = self.grid
            if g.cycling is not None and g.cycling.any():
                self.spikes.update(g.idx, g.cycling, g.down, int(room.get("frame", 0)))
                classes[..., CH["spikes_down"]] = g.down
                classes[..., CH["spikes_flip"]] = self.spikes.flip_in()
            obs["tiles"][:] = _window(self.grid, classes, px, py)
            obs["player"][PLAYER_PATH] = _path(self.grid, classes, raw.get("npcs", []), px, py)
        return obs, info


# --------------------------------------------------------------------------- pieces

def _player(p: dict, prev_action: tuple[int, int]) -> np.ndarray:
    f = dict.fromkeys(S.PLAYER_FEATURES, 0.0)
    f["vx"], f["vy"] = p["vx"] * V_PLAYER, p["vy"] * V_PLAYER
    f["red"] = p.get("hearts", 0) / S.HEART_SCALE
    f["max_red"] = p.get("max_hearts", 0) / S.HEART_SCALE
    f["soul"] = p.get("soul", 0) / S.HEART_SCALE
    # black_mask has one bit per full soul heart that is black.
    f["black"] = 2 * bin(int(p.get("black_mask", 0))).count("1") / S.HEART_SCALE
    f["bone"] = 2 * p.get("bone", 0) / S.HEART_SCALE
    f["iframes"] = min(p.get("iframes", 0) / S.IFRAME_SCALE, 1.0)
    f["speed"] = p.get("speed", 0) / S.SPEED_SCALE
    f["fire_delay"] = p.get("max_fire_delay", 0) / S.FIRE_DELAY_SCALE
    f["shot_speed"] = p.get("shot_speed", 0) / S.SHOT_SPEED_SCALE
    f["range"] = p.get("range", 0) / S.TILE / S.RANGE_SCALE
    f["damage"] = p.get("damage", 0) / S.DAMAGE_SCALE
    f["can_fly"] = float(bool(p.get("can_fly")))
    weapons = int(p.get("weapons", 0))
    charge = any(weapons & (1 << t) for t in S.CHARGE_WEAPON_TYPES)
    f["weapon_charge"], f["weapon_normal"] = float(charge), float(not charge)
    f["charge_level"] = 0.0   # not readable in vanilla (SPEC §8); M6
    active = int(p.get("active") or 0)
    f["has_active"] = float(active > 0)
    if active > 0 and p.get("active_max"):
        f["active_charge"] = min(p.get("active_charge", 0) / p["active_max"], 1.0)
    move, shoot = prev_action
    f[f"prev_move_{S.MOVE[move]}"] = 1.0
    f[f"prev_shoot_{S.SHOOT[shoot]}"] = 1.0
    f["radius"] = p.get("size", 0) / S.TILE
    f["fire_cooldown"] = min(max(p.get("fire_delay", 0), 0) / S.FIRE_DELAY_SCALE, 1.0)
    f["spectral"] = float(bool(p.get("spectral")))
    f["piercing"] = float(bool(p.get("piercing")))
    f["homing_tears"] = float(bool(p.get("homing")))
    # `explosive` is sent since mod 0.3.7; the two weapons show in older logs too.
    f["explosive_tears"] = float(bool(p.get("explosive"))
                                 or any(weapons & (1 << t) for t in S.WEAPONS_EXPLOSIVE))
    return np.array([f[k] for k in S.PLAYER_FEATURES], np.float32)


def _room(room: dict) -> np.ndarray:
    f = dict.fromkeys(S.ROOM_FEATURES, 0.0)
    shape = int(room.get("shape", 1))
    if 1 <= shape <= len(S.ROOM_SHAPES):
        f[f"shape_{S.ROOM_SHAPES[shape - 1]}"] = 1.0
    f["is_clear"] = float(bool(room.get("clear")))
    f["ambush_active"] = float(bool(room.get("ambush")))
    f["time_in_room"] = min(room.get("frame", 0) / S.ROOM_TIME_SCALE, 1.0)
    return np.array([f[k] for k in S.ROOM_FEATURES], np.float32)


def _enemy_npcs(npcs):
    """The NPCs that are enemies: active, not fireplaces, not on the player's side."""
    for _, n in _indexed_enemies(npcs):
        yield n


def _indexed_enemies(npcs):
    for i, n in enumerate(npcs):
        if not n.get("active") or n.get("type") == ENTITY_FIREPLACE:
            continue
        if int(n.get("eflags", 0)) & (S.ENTITY_FLAG_CHARM | S.ENTITY_FLAG_FRIENDLY):
            continue
        yield i, n


def _enemies(npcs, px, py, pvx, pvy, obs, info, frame, seen):
    rows, shield = [], tracks.shielding(npcs)
    for i, n in _indexed_enemies(npcs):
        t = seen[i]
        beam = aim = (0.0,) * 5
        if t is not None and t.beams:
            line = (1.0, *tracks.beam_rows((n["x"] - px) / S.TILE, (n["y"] - py) / S.TILE,
                                           t.axis, t.beams))
            beam, aim = (beam, line) if t.aimed else (line, aim)
        dx, dy = (n["x"] - px) / S.TILE, (n["y"] - py) / S.TILE
        max_hp = n.get("max_hp") or 0
        state = n.get("state")
        rows.append((dx * dx + dy * dy, (
            dx, dy, n["vx"] * V_ENTITY - pvx * V_PLAYER, n["vy"] * V_ENTITY - pvy * V_PLAYER,
            n["size"] / S.TILE,
            (n.get("hp", 0) / max_hp) if max_hp > 0 else 0.0,
            float(bool(n.get("boss"))), float(bool(n.get("flying"))),
            float(tracks.invulnerable(n, shield)),
            float(n.get("coll", 1) == 0),
            float(state in S.NPC_STATES_ATTACKING),
            float(state == S.NPC_STATE_JUMP),
            min(max(-n.get("off_y", 0) / S.TILE, 0.0), S.HEIGHT_CLIP),
            float(n.get("champion", -1) not in (-1, None)),
            float((n.get("type"), n.get("var", 0)) in S.EXPLODING_ENEMIES),
            min((frame - t.since) / S.STATE_TIME_SCALE, 1.0) if t is not None else 0.0,
            *beam, *aim,
        )))
    _fill(rows, obs, "enemies", S.K_ENEMIES, info)


def _projectiles(projs, px, py, pvx, pvy, obs, info):
    rows = []
    for pr in projs:
        flags = int(pr.get("flags", 0))
        if flags & S.PROJ_CANT_HIT_PLAYER:
            continue
        dx, dy = (pr["x"] - px) / S.TILE, (pr["y"] - py) / S.TILE
        vx, vy = pr["vx"] * V_ENTITY - pvx * V_PLAYER, pr["vy"] * V_ENTITY - pvy * V_PLAYER
        vv = vx * vx + vy * vy
        t = 0.0 if vv < 1e-9 else min(max(-(dx * vx + dy * vy) / vv, 0.0), S.TCA_HORIZON)
        cx, cy = dx + vx * t, dy + vy * t
        dca = math.hypot(cx, cy)
        dist = math.hypot(dx, dy)
        # Threatening ones (will pass close within the horizon) first, by time;
        # then the rest by current distance.
        key = (0, t) if dca < S.THREAT_DCA else (1, dist)
        rows.append((key, (
            dx, dy, vx, vy, pr["size"] / S.TILE,
            pr.get("height", 0) / S.TILE, pr.get("fall_speed", 0) / S.TILE,
            t / S.TCA_HORIZON, dca,
            pr.get("fall_accel", 0) / S.TILE,
            float(bool(flags & S.PROJ_HOMING)),
            float(bool(flags & S.PROJ_EXPLODES)),
            # Flags only: CurvingStrength is 0.01 on many unflagged shots (Monstro)
            # with no clear turning in the logs [VERIFY].
            float(bool(flags & S.PROJ_CURVED)),
        )))
    _fill(rows, obs, "projectiles", S.M_PROJECTILES, info)


def _hazards(creep, lasers, bombs, px, py, obs, info, effects, turns):
    # Rows follow S.HAZARD_FEATURES:
    # is_creep, is_laser, is_bomb, dx, dy, cos, sin, length, radius, age, is_effect,
    # creep_hurts, turn
    rows = []
    for c in creep:
        dx, dy = (c["x"] - px) / S.TILE, (c["y"] - py) / S.TILE
        r = c["size"] / S.TILE
        rows.append((math.hypot(dx, dy) - r,
                     (1.0, 0.0, 0.0, dx, dy, 0.0, 0.0, 0.0, r, 0.0, 0.0,
                      float(c.get("var") not in S.CREEP_HARMLESS), 0.0)))
    for b in bombs:
        dx, dy = (b["x"] - px) / S.TILE, (b["y"] - py) / S.TILE
        r = S.BOMB_BLAST_RADIUS * (b.get("radius_mult") or 1.0) / S.TILE
        age = min(b.get("age", 0) / S.BOMB_AGE_SCALE, 1.0)
        rows.append((math.hypot(dx, dy) - r,
                     (0.0, 0.0, 1.0, dx, dy, 0.0, 0.0, 0.0, r, age, 0.0, 0.0, 0.0)))
    for e in effects:
        dx, dy = (e["x"] - px) / S.TILE, (e["y"] - py) / S.TILE
        r = e.get("size", 0) / S.TILE
        rows.append((math.hypot(dx, dy) - r,
                     (0.0, 0.0, 0.0, dx, dy, 0.0, 0.0, 0.0, r, 0.0, 1.0, 0.0, 0.0)))
    for las, rate in zip(lasers, turns, strict=True):
        dx, dy = (las["x"] - px) / S.TILE, (las["y"] - py) / S.TILE
        half_w = las.get("size", 0) / S.TILE
        if las.get("circle"):
            r = las.get("radius", 0) / S.TILE
            rows.append((abs(math.hypot(dx, dy) - r),
                         (0.0, 1.0, 0.0, dx, dy, 0.0, 0.0, 0.0, r, 0.0, 0.0, 0.0, 0.0)))
            continue
        a = math.radians(las.get("angle", 0.0))
        cos, sin = math.cos(a), math.sin(a)
        length = 0.0
        if "ex" in las:
            length = math.hypot(las["ex"] - las["x"], las["ey"] - las["y"]) / S.TILE
        # Distance from the player (origin) to the segment.
        t = min(max(-(dx * cos + dy * sin), 0.0), length)
        d = math.hypot(dx + cos * t, dy + sin * t) - half_w
        rows.append((d, (0.0, 1.0, 0.0, dx, dy, cos, sin, length, half_w,
                         0.0, 0.0, 0.0,
                         max(min(rate / S.BEAM_TURN_SCALE, S.BEAM_TURN_CLIP), -S.BEAM_TURN_CLIP))))
    _fill(rows, obs, "hazards", S.H_HAZARDS, info)


def _fill(rows, obs, name, k, info):
    rows.sort(key=lambda r: r[0])
    if len(rows) > k:
        info.overflow[name] = len(rows) - k
    for i, (_, feats) in enumerate(rows[:k]):
        obs[name][i] = feats
        obs[f"{name}_mask"][i] = True


def _room_classes(grid: RoomGrid, npcs, slots=()) -> np.ndarray:
    """The room's tile classes with solid entities added: fireplaces, machines, beggars."""
    classes = grid.classes.copy()
    for n in npcs:   # fireplaces are entities, not grid cells (SPEC §5.3)
        if n.get("type") == ENTITY_FIREPLACE and n.get("coll", 0) != 0:
            c, r = grid.tile_of(n["x"], n["y"])
            if 0 <= r < grid.h and 0 <= c < grid.w:
                classes[r, c, CH["shootable"]] = 1
    for s in slots:  # machines and beggars: solid entities that tears don't clear
        if s.get("coll", 0) != 0:
            c, r = grid.tile_of(s["x"], s["y"])
            if 0 <= r < grid.h and 0 <= c < grid.w:
                classes[r, c, CH["rock"]] = 1
    return classes


# Tiles a walker can't enter (an open door leads out of the room).
_BLOCKING = [CH[k] for k in ("wall", "rock", "shootable", "pit", "door_closed", "door_open")]


def _path(grid: RoomGrid, classes, npcs, px, py) -> tuple[float, float, float, float]:
    """schema v7 path_dx, path_dy, path_dist, path_none (bridge/pathing.py)."""
    pc, pr = grid.tile_of(px, py)
    if not (0 <= pr < grid.h and 0 <= pc < grid.w):
        return 0.0, 0.0, 1.0, 1.0
    passable = ~classes[..., _BLOCKING].any(-1)
    sources = np.zeros((grid.h, grid.w), bool)
    for n in _enemy_npcs(npcs):
        c, r = grid.tile_of(n["x"], n["y"])
        if 0 <= r < grid.h and 0 <= c < grid.w:
            sources[r, c] = True
    out = pathing.features(np, *pathing.hint(np, passable, sources, pc, pr))
    return tuple(float(v) for v in out)


def _window(grid: RoomGrid, classes, px, py) -> np.ndarray:
    pc, pr = grid.tile_of(px, py)
    win = np.zeros((S.WINDOW_H, S.WINDOW_W, len(S.TILE_CHANNELS)), np.float32)
    win[..., CH["wall"]] = 1      # outside the room counts as wall
    r0, c0 = pr - S.WINDOW_H // 2, pc - S.WINDOW_W // 2
    rs, re = max(r0, 0), min(r0 + S.WINDOW_H, grid.h)
    cs, ce = max(c0, 0), min(c0 + S.WINDOW_W, grid.w)
    if rs < re and cs < ce:
        win[rs - r0:re - r0, cs - c0:ce - c0] = classes[rs:re, cs:ce]
    return win
