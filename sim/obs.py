"""The §7 observation of a sim state, in JAX (jit/vmap-safe).

This mirrors `bridge/encode.py` operation by operation: the policy must see sim
rooms exactly as the encoder shows it real rooms. `tests/test_sim_parity.py`
converts sim states to the mod's raw message (`sim/raw.py`), runs the real
encoder on them and compares every field, so any drift fails a test.

Velocities follow the encoder's convention, including its quirk: it scales every
raw `Velocity` by VELOCITY_PER_UPDATE (2), which is right for the player but
doubles NPC and projectile speeds (they move 1 x Velocity per update; measured
2026-12-19). Relative velocities therefore come out as (2*v_entity - v_player)/40
in world units. Fixing that is an encoder change (schema bump), and this file
follows it through the parity test.
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

from bridge import schema as S
from sim import config as C
from sim import room as R
from sim.state import State

F32 = jnp.float32
V = S.VELOCITY_PER_UPDATE / S.TILE        # raw Velocity -> encoded, as in encode.py
_CH = {n: i for i, n in enumerate(S.TILE_CHANNELS)}
_TILE_CHANNEL = {C.WALL: "wall", C.ROCK: "rock", C.PIT: "pit", C.DOOR: "door_closed"}


def _player(s: State) -> jax.Array:
    f = {k: F32(0.0) for k in S.PLAYER_FEATURES}
    raw_v = s.pl_vel * C.PLAYER_RAW_PER_WORLD
    f["vx"], f["vy"] = raw_v[0] * V, raw_v[1] * V
    rel = s.pl_pos / S.TILE
    f["tile_dx"], f["tile_dy"] = rel[0] - jnp.floor(rel[0] + 0.5), rel[1] - jnp.floor(rel[1] + 0.5)
    f["red"] = s.pl_hearts / S.HEART_SCALE
    f["max_red"] = s.pl_max_hearts / S.HEART_SCALE
    f["iframes"] = jnp.minimum(s.pl_iframes / S.IFRAME_SCALE, 1.0)
    f["speed"] = s.pl_speed / S.SPEED_SCALE
    f["fire_delay"] = s.pl_fire_delay / S.FIRE_DELAY_SCALE
    f["shot_speed"] = s.pl_shot_speed / S.SHOT_SPEED_SCALE
    f["range"] = s.pl_range / S.TILE / S.RANGE_SCALE
    f["damage"] = s.pl_damage / S.DAMAGE_SCALE
    f["weapon_normal"] = F32(1.0)
    for i, m in enumerate(S.MOVE):
        f[f"prev_move_{m}"] = (s.prev_move == i).astype(F32)
    for i, m in enumerate(S.SHOOT):
        f[f"prev_shoot_{m}"] = (s.prev_shoot == i).astype(F32)
    f["radius"] = F32(C.PLAYER_RADIUS / S.TILE)
    f["fire_cooldown"] = jnp.minimum(jnp.maximum(s.pl_fire_cd, 0.0) / S.FIRE_DELAY_SCALE, 1.0)
    return jnp.stack([jnp.asarray(f[k], F32) for k in S.PLAYER_FEATURES])


def _sorted(rows: jax.Array, key: jax.Array, valid: jax.Array, k: int):
    """Rows ordered by key (stable, like Python's sort), invalid ones last; first k kept."""
    order = jnp.argsort(jnp.where(valid, key, jnp.inf), stable=True)[:k]
    mask = valid[order]
    return jnp.where(mask[:, None], rows[order], 0.0), mask


def _rel_vel(s: State, vel: jax.Array) -> jax.Array:
    return (vel * C.OTHER_RAW_PER_WORLD - s.pl_vel * C.PLAYER_RAW_PER_WORLD) * V


def _enemies(s: State):
    d = (s.en_pos - s.pl_pos) / S.TILE
    v = _rel_vel(s, s.en_vel)
    zero = jnp.zeros_like(s.en_hp)
    hp_frac = jnp.where(s.en_max_hp > 0, s.en_hp / jnp.where(s.en_max_hp > 0, s.en_max_hp, 1.0),
                        0.0)
    cols = {
        "dx": d[:, 0], "dy": d[:, 1], "vx": v[:, 0], "vy": v[:, 1],
        "radius": s.en_radius / S.TILE, "hp_frac": hp_frac,
        "is_flying": s.en_flying.astype(F32),
        "attacking": C.attacking(s.en_arch, s.en_timer, s.en_telegraph).astype(F32),
    }
    rows = jnp.stack([cols.get(k, zero) for k in S.ENEMY_FEATURES], -1)
    return _sorted(rows, (d * d).sum(-1), s.en_alive, S.K_ENEMIES)


def _projectiles(s: State):
    d = (s.pr_pos - s.pl_pos) / S.TILE
    v = _rel_vel(s, s.pr_vel)
    vv = (v * v).sum(-1)
    t = jnp.where(vv < 1e-9, 0.0,
                  jnp.clip(-(d * v).sum(-1) / jnp.where(vv < 1e-9, 1.0, vv), 0.0, S.TCA_HORIZON))
    closest = d + v * t[:, None]
    dca = jnp.linalg.norm(closest, axis=-1)
    dist = jnp.linalg.norm(d, axis=-1)
    # Threatening first by time, then the rest by distance (encode.py's (0, t) / (1, dist)).
    # t <= TCA_HORIZON, so a small offset separates the groups; a large one (1e6) would
    # round distances to 1/16 tile in float32 and reorder near-ties.
    key = jnp.where(dca < S.THREAT_DCA, t, S.TCA_HORIZON + 1.0 + dist)
    zero = jnp.zeros_like(t)
    cols = {
        "dx": d[:, 0], "dy": d[:, 1], "vx": v[:, 0], "vy": v[:, 1],
        "radius": s.pr_radius / S.TILE, "height": s.pr_height / S.TILE,
        "tca": t / S.TCA_HORIZON, "dca": dca,
    }
    rows = jnp.stack([cols.get(k, zero) for k in S.PROJECTILE_FEATURES], -1)
    return _sorted(rows, key, s.pr_alive, S.M_PROJECTILES)


def _window(s: State) -> jax.Array:
    classes = jnp.zeros(s.tiles.shape + (len(S.TILE_CHANNELS),), F32)
    for code, ch in _TILE_CHANNEL.items():
        classes = classes.at[..., _CH[ch]].set((s.tiles == code).astype(F32))
    ph, pw = S.WINDOW_H // 2, S.WINDOW_W // 2
    padded = jnp.pad(classes, ((ph, ph), (pw, pw), (0, 0)))
    outside = jnp.pad(jnp.zeros(s.tiles.shape, bool), ((ph, ph), (pw, pw)), constant_values=True)
    padded = padded.at[..., _CH["wall"]].set(jnp.where(outside, 1.0, padded[..., _CH["wall"]]))
    c, r = R.tile_of(s.pl_pos)
    h, w = s.tiles.shape
    r = jnp.clip(r, -ph, h - 1 + ph)
    c = jnp.clip(c, -pw, w - 1 + pw)
    return jax.lax.dynamic_slice(padded, (r, c, 0), (S.WINDOW_H, S.WINDOW_W, len(S.TILE_CHANNELS)))


def _room(s: State) -> jax.Array:
    f = {k: F32(0.0) for k in S.ROOM_FEATURES}
    f["shape_1x1"] = F32(1.0)
    f["is_clear"] = (~s.en_alive.any()).astype(F32)
    f["time_in_room"] = jnp.minimum(s.frame / S.ROOM_TIME_SCALE, 1.0)
    return jnp.stack([jnp.asarray(f[k], F32) for k in S.ROOM_FEATURES])


def observe(s: State) -> dict[str, jax.Array]:
    """One environment's observation; dict keys and shapes are `schema.OBS_SPEC`."""
    enemies, enemies_mask = _enemies(s)
    projectiles, projectiles_mask = _projectiles(s)
    return {
        "player": _player(s),
        "enemies": enemies.astype(F32), "enemies_mask": enemies_mask,
        "projectiles": projectiles.astype(F32), "projectiles_mask": projectiles_mask,
        "hazards": jnp.zeros((S.H_HAZARDS, len(S.HAZARD_FEATURES)), F32),
        "hazards_mask": jnp.zeros((S.H_HAZARDS,), bool),
        "tiles": _window(s),
        "room": _room(s),
        "active_item": jnp.int32(0),
    }
