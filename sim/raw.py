"""One sim state -> the mod's raw `obs` message (mod/extract.lua's shape). NumPy only.

Used by the parity test (feed it to `bridge.encode.Encoder` and compare with
`sim.obs.observe`) and for replaying sim episodes with the real-game tools.
Field names and units follow `tests/fixtures.py raw_obs` and the mod: world
units, the game's `Velocity` (player: world/update x 0.5; everything else x 1).
"""

from __future__ import annotations

import numpy as np

from bridge.schema import SCHEMA_VERSION
from sim import config as C
from sim.state import State

G0 = (60.0, 140.0)          # world position of grid tile 0 (any value works; relative obs)

# GridEntityType / GridCollisionClass per tile code (enums.lua; same as tests/fixtures.py).
_GRID = {
    C.FLOOR: (0, 0),        # (type, collision)
    C.WALL: (15, 4),        # GRID_WALL, COLLISION_WALL
    C.ROCK: (2, 3),         # GRID_ROCK, COLLISION_SOLID
    C.PIT: (7, 1),          # GRID_PIT, COLLISION_PIT
    C.DOOR: (16, 4),        # GRID_DOOR, COLLISION_WALL
    C.POOP: (14, 3),        # GRID_POOP, COLLISION_SOLID (State shows the damage)
    C.SPIKES: (8, 0),       # GRID_SPIKES, COLLISION_NONE
    C.SPIKES_CYCLE: (9, 0),  # GRID_SPIKES_ONOFF; State 0 = up, 1 = down
    C.FIRE: (0, 0),         # floor: fireplaces are entities (EntityType 33), below
    C.VOID: (0, 0),         # an L room's cut-out quarter: plain floor in the game's grid
}
ENTITY_FIREPLACE = 33
WEAPON_TEARS = 1            # WeaponType.WEAPON_TEARS
PROJ_WIGGLE = 1 << 5        # ProjectileFlags.WIGGLE: one of schema.PROJ_CURVED
# Vis by its number of beams, and Rage Creep for a clinger: in schema.BEAM_EMITTERS.
ENTITY_VIS, VIS_VARIANT, ENTITY_RAGE_CREEP = 39, {1: 0, 2: 1, 4: 3}, 241
# Timed lasers whose line is shown: in schema.AIMED_EMITTERS and BEAM_EMITTERS.
ENTITY_EYE, ENTITY_RED_GHOST = 60, 285
PROJ_SMART = 1 << 0         # ProjectileFlags.SMART: one of schema.PROJ_HOMING
PROJ_EXPLODE = 1 << 1       # ProjectileFlags.EXPLODE: one of schema.PROJ_EXPLODES


def unbatch(state: State, i: int) -> State:
    """Environment `i` of a batched state, as NumPy arrays."""
    return State(*(np.asarray(x)[i] for x in state))


def to_raw(state: State, frame0: int = 0, room_idx: int = 0) -> dict:
    """The raw message for one (unbatched) state."""
    s = State(*(np.asarray(x) for x in state))
    gx, gy = G0
    # The room's own grid: the sim pads every room to GRID_H x GRID_W with OUTSIDE,
    # always at the bottom and right.
    inside = s.tiles != C.OUTSIDE
    h = int(inside.any(1).sum())
    w = int(inside.any(0).sum())
    s = s._replace(tiles=s.tiles[:h, :w], tile_hp=np.asarray(s.tile_hp)[:h, :w],
                   spike_phase=s.spike_phase[:h, :w])
    pr = float(C.PLAYER_RAW_PER_WORLD)
    orr = float(C.OTHER_RAW_PER_WORLD)

    types = np.zeros((h, w), np.int32)
    colls = np.zeros((h, w), np.int32)
    for code, (t, k) in _GRID.items():
        types[s.tiles == code] = t
        colls[s.tiles == code] = k
    states = np.where(s.tiles == C.POOP,
                      np.round(1000 - 250 * np.asarray(s.tile_hp)), 0).astype(np.int32)
    down = (s.tiles == C.SPIKES_CYCLE) & ~C.spikes_up(s.frame, s.frame0, s.spike_phase)
    states = np.where(down, 1, states)
    doors = [{"slot": i, "idx": int(r * w + c), "open": False, "locked": False}
             for i, (r, c) in enumerate(zip(*np.nonzero(s.tiles == C.DOOR), strict=True))]
    j = lambda a: ",".join(map(str, a.reshape(-1).tolist()))  # noqa: E731

    attacking = C.attacking(s.en_arch, s.en_timer, s.en_telegraph, s.en_guard, s.en_open,
                            s.en_dash, s.en_armed, s.en_gun_t, s.en_move,
                            s.en_trig, s.en_wind, s.en_hold)
    vuln = C.vulnerable(s.en_guard, s.en_open)
    ghost = C.airborne_ghost(s.en_arch, s.en_hop_left, s.en_ghost)
    height = C.hop_height(s.en_arch, s.en_hop_left, s.en_hop_dur, s.en_hop_height, s.en_ghost)
    npcs = []
    for e in np.flatnonzero(s.en_alive):
        arch = int(s.en_arch[e])
        # One NpcState: in the air it's JUMP even when also attacking (an open Host-like
        # guard on a slamming boss); obs.py masks `attacking` the same way.
        state = (C.NPC_STATE_JUMP if ghost[e]
                 else C.NPC_STATE_ATTACK if attacking[e]
                 else C.NPC_STATE_IDLE if arch == C.ARCH_SHOOTER else C.NPC_STATE_MOVE)
        kind = (C.ARCH_ENTITY_TYPE[arch], 0)
        if s.en_explode[e]:
            kind = (C.ENTITY_BOOMFLY, 0)
        elif s.en_trig[e] and s.en_beams[e] > 0:
            kind = ((ENTITY_RAGE_CREEP, 0) if s.en_cling[e] >= 0
                    else (ENTITY_VIS, VIS_VARIANT[int(s.en_beams[e])]))
        elif s.en_laser[e] and s.en_shown[e]:
            kind = (ENTITY_RED_GHOST if s.en_lcard[e] else ENTITY_EYE, 0)
        npcs.append({
            "x": gx + float(s.en_pos[e, 0]), "y": gy + float(s.en_pos[e, 1]),
            "vx": float(s.en_vel[e, 0]) * orr, "vy": float(s.en_vel[e, 1]) * orr,
            "size": float(s.en_radius[e]),
            # `sub` tells the slots apart: EnemyTracks matches by type, variant, subtype, age.
            "type": kind[0], "var": kind[1], "sub": int(e),
            "age": int(s.frame - s.en_born[e]),
            "hp": float(s.en_hp[e]), "max_hp": float(s.en_max_hp[e]),
            "active": True, "vuln": bool(vuln[e]), "boss": bool(s.en_boss[e]),
            "flying": bool(s.en_flying[e]),
            # EntityCollisionClass 0 (none) in the air, 4 (all) otherwise.
            "invinc": False, "coll": 0 if (ghost[e] or s.en_under[e]) else 4, "visible": True,
            "state": state, "segment": bool(s.en_parent[e] >= 0),
            "off_y": -float(height[e]), "champion": 0 if s.en_champion[e] else -1,
            "eflags": 0,
        })
    for r, c in zip(*np.nonzero(s.tiles == C.FIRE), strict=True):
        npcs.append({
            "x": gx + float(c) * C.TILE, "y": gy + float(r) * C.TILE, "vx": 0.0, "vy": 0.0,
            "size": 13.0, "type": ENTITY_FIREPLACE, "var": 0, "sub": 0,
            "hp": float(s.tile_hp[r, c]), "max_hp": C.FIRE_HP, "active": True, "vuln": True,
            "boss": False, "flying": False, "invinc": False, "coll": 4, "visible": True,
        })
    projectiles = [{
        "x": gx + float(s.pr_pos[p, 0]), "y": gy + float(s.pr_pos[p, 1]),
        "vx": float(s.pr_vel[p, 0]) * orr, "vy": float(s.pr_vel[p, 1]) * orr,
        "size": float(s.pr_radius[p]), "height": float(s.pr_height[p]),
        "fall_speed": float(s.pr_fall_speed[p]), "fall_accel": float(s.pr_fall_accel[p]),
        "flags": ((PROJ_WIGGLE if s.pr_curved[p] else 0) | (PROJ_SMART if s.pr_homing[p] else 0)
                  | (PROJ_EXPLODE if s.pr_boom[p] else 0)),
        "var": 0,
    } for p in np.flatnonzero(s.pr_alive)]
    tears = [{
        "x": gx + float(s.te_pos[t, 0]), "y": gy + float(s.te_pos[t, 1]),
        "vx": float(s.te_vel[t, 0]) * orr, "vy": float(s.te_vel[t, 1]) * orr,
        "size": C.TEAR_RADIUS, "height": -23.0, "fall_speed": 0.0,
    } for t in np.flatnonzero(s.te_alive)]

    creep = [{
        "x": gx + float(s.cr_pos[c, 0]), "y": gy + float(s.cr_pos[c, 1]),
        "size": float(s.cr_radius[c]), "scale": 1.0,
        "timeout": int(min(float(s.cr_life[c]), 1e6)),
        "var": C.CREEP_VARIANT[int(s.cr_kind[c])],
    } for c in np.flatnonzero(s.cr_alive)]

    lasers = []
    for z in np.flatnonzero(s.lz_alive):
        x, y = gx + float(s.lz_pos[z, 0]), gy + float(s.lz_pos[z, 1])
        a = np.deg2rad(float(s.lz_ang[z]))
        n = float(s.lz_len[z])
        half = float(s.lz_half[z])
        lasers.append({
            "x": x, "y": y, "size": half, "angle": float(s.lz_ang[z]),
            "timeout": int(s.lz_life[z]), "circle": False, "radius": 0.0,
            "var": C.LASER_VAR_THICK if half == C.LASER_HALF_THICK else C.LASER_VAR_THIN,
            "ex": x + np.cos(a) * n, "ey": y + np.sin(a) * n,
        })
    bombs = [{
        "x": gx + float(s.bm_pos[b, 0]), "y": gy + float(s.bm_pos[b, 1]), "vx": 0.0, "vy": 0.0,
        "size": 15.0, "var": C.BOMB_VARIANT_TROLL, "spawner": C.ENTITY_LITTLE_HORN,
        "age": int(round(float(s.bm_age[b]))), "radius_mult": 1.0,
    } for b in np.flatnonzero(s.bm_alive)]

    frame = int(s.frame)
    return {
        "v": SCHEMA_VERSION, "t": "obs", "frame": frame0 + frame, "step": int(s.steps),
        "mode": "sim", "timeout": False, "human": 0, "sim": True,
        "player": {
            "x": gx + float(s.pl_pos[0]), "y": gy + float(s.pl_pos[1]),
            "vx": float(s.pl_vel[0]) * pr, "vy": float(s.pl_vel[1]) * pr,
            "size": float(s.pl_radius),
            "hearts": int(s.pl_hearts), "max_hearts": int(s.pl_max_hearts),
            "soul": int(s.pl_soul), "black_mask": 0, "bone": 0, "eternal": 0,
            "iframes": int(s.pl_iframes), "speed": float(s.pl_speed),
            "max_fire_delay": float(s.pl_fire_delay), "fire_delay": float(s.pl_fire_cd),
            "shot_speed": float(s.pl_shot_speed), "range": float(s.pl_range),
            "damage": float(s.pl_damage), "can_fly": False, "weapons": 1 << WEAPON_TEARS,
            "active": int(s.pl_active), "active_charge": int(s.pl_active_charge),
            "active_max": int(s.pl_active_max),
            "spectral": False, "piercing": False, "homing": False,
            "explosive": bool(s.pl_explosive),
        },
        "npcs": npcs, "projectiles": projectiles, "tears": tears,
        "lasers": lasers, "creep": creep, "pickups": [], "bombs": bombs, "effects": [], "slots": [],
        "truncated": {},
        "room": {
            "shape": int(s.room_shape), "type": 1, "w": w, "h": h, "tl_x": gx - 20, "tl_y": gy - 20,
            "g0_x": gx, "g0_y": gy, "frame": frame, "clear": not bool(s.en_alive.any()),
            "ambush": False, "alive": len(npcs), "stage": 1, "stage_type": 0,
            "idx": room_idx, "doors": doors,
            "grid": {"types": j(types), "states": j(states), "colls": j(colls)},
        },
    }
