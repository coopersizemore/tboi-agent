"""The §7 observation of a sim state, in JAX (jit/vmap-safe).

This mirrors `bridge/encode.py` operation by operation: the policy must see sim
rooms exactly as the encoder shows it real rooms. `tests/test_sim_parity.py`
converts sim states to the mod's raw message (`sim/raw.py`), runs the real
encoder on them and compares every field, so any drift fails a test.

The sim keeps every velocity in world units per update, which is what the encoder
recovers from the game's `Velocity` since schema v6, so velocities here are simply
(v_entity - v_player) / TILE.
"""

from __future__ import annotations

import jax
import jax.numpy as jnp

from bridge import schema as S
from sim import config as C
from sim import room as R
from sim.state import State

F32 = jnp.float32
_CH = {n: i for i, n in enumerate(S.TILE_CHANNELS)}
# VOID (an L room's cut-out quarter) has no channel: the game reports it as floor.
# OUTSIDE (past a smaller room's grid) is wall, as the encoder shows anything off-grid.
_TILE_CHANNEL = {C.WALL: "wall", C.ROCK: "rock", C.PIT: "pit", C.DOOR: "door_closed",
                 C.POOP: "shootable", C.FIRE: "shootable", C.SPIKES: "spikes",
                 C.SPIKES_CYCLE: "spikes",
                 C.OUTSIDE: "wall"}


def _player(s: State) -> jax.Array:
    f = {k: F32(0.0) for k in S.PLAYER_FEATURES}
    f["vx"], f["vy"] = s.pl_vel[0] / S.TILE, s.pl_vel[1] / S.TILE
    rel = s.pl_pos / S.TILE
    f["tile_dx"], f["tile_dy"] = rel[0] - jnp.floor(rel[0] + 0.5), rel[1] - jnp.floor(rel[1] + 0.5)
    f["red"] = s.pl_hearts / S.HEART_SCALE
    f["max_red"] = s.pl_max_hearts / S.HEART_SCALE
    f["soul"] = s.pl_soul / S.HEART_SCALE
    has_active = s.pl_active > 0
    f["has_active"] = has_active.astype(F32)
    f["active_charge"] = jnp.where(
        has_active & (s.pl_active_max > 0),
        jnp.minimum(s.pl_active_charge / jnp.maximum(s.pl_active_max, 1), 1.0), 0.0)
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
    f["radius"] = s.pl_radius / S.TILE
    f["fire_cooldown"] = jnp.minimum(jnp.maximum(s.pl_fire_cd, 0.0) / S.FIRE_DELAY_SCALE, 1.0)
    for i, k in enumerate(("path_dx", "path_dy", "path_dist", "path_none")):
        f[k] = s.pl_path[i]                    # env.path_hint, same code as encode.py `_path`
    f["explosive_tears"] = s.pl_explosive.astype(F32)
    return jnp.stack([jnp.asarray(f[k], F32) for k in S.PLAYER_FEATURES])


def _sorted(rows: jax.Array, key: jax.Array, valid: jax.Array, k: int):
    """Rows ordered by key (stable, like Python's sort), invalid ones last; first k kept."""
    order = jnp.argsort(jnp.where(valid, key, jnp.inf), stable=True)[:k]
    mask = valid[order]
    return jnp.where(mask[:, None], rows[order], 0.0), mask


def _rel_vel(s: State, vel: jax.Array) -> jax.Array:
    return (vel - s.pl_vel) / S.TILE


def _pending_beams(s: State, d: jax.Array) -> dict[str, jax.Array]:
    """The beam_* and aim_* features (encode.py via bridge/tracks.py `beam_rows`): emitters
    that are attacking along a known line and haven't fired yet. `d`: player -> enemy, tiles."""
    lined = s.en_laser & s.en_shown
    aimed = lined & ~s.en_lcard
    beams = jnp.where(lined, 1, jnp.where(s.en_trig, s.en_beams, 0))
    pending = s.en_alive & (beams > 0) & (s.en_code & 1 > 0) & ~s.en_fired
    x, y = s.en_baxis[:, 0], s.en_baxis[:, 1]
    u = jnp.stack([jnp.stack([x, y], -1), jnp.stack([-x, -y], -1),
                   jnp.stack([-y, x], -1), jnp.stack([y, -x], -1)], 1)          # (E, 4, 2)
    t = jnp.maximum(-(d[:, None, :] * u).sum(-1), 0.0)
    q = d[:, None, :] + u * t[..., None]
    far = jnp.where(jnp.arange(4)[None, :] < beams[:, None], (q * q).sum(-1), jnp.inf)
    i = jnp.argmin(far, 1)[:, None, None]
    q, u = jnp.take_along_axis(q, i, 1)[:, 0], jnp.take_along_axis(u, i, 1)[:, 0]
    out = {}
    for name, on in (("beam", pending & ~aimed), ("aim", pending & aimed)):
        out |= {f"{name}_pending": on.astype(F32), f"{name}_dx": q[:, 0] * on,
                f"{name}_dy": q[:, 1] * on, f"{name}_cos": u[:, 0] * on,
                f"{name}_sin": u[:, 1] * on}
    return out


def _enemies(s: State):
    d = (s.en_pos - s.pl_pos) / S.TILE
    v = _rel_vel(s, s.en_vel)
    zero = jnp.zeros_like(s.en_hp)
    ghost = C.airborne_ghost(s.en_arch, s.en_hop_left, s.en_ghost)
    height = C.hop_height(s.en_arch, s.en_hop_left, s.en_hop_dur, s.en_hop_height, s.en_ghost)
    hp_frac = jnp.where(s.en_max_hp > 0, s.en_hp / jnp.where(s.en_max_hp > 0, s.en_max_hp, 1.0),
                        0.0)
    cols = {
        "dx": d[:, 0], "dy": d[:, 1], "vx": v[:, 0], "vy": v[:, 1],
        "radius": s.en_radius / S.TILE, "hp_frac": hp_frac,
        "is_flying": s.en_flying.astype(F32),
        "is_boss": s.en_boss.astype(F32), "is_champion": s.en_champion.astype(F32),
        "attacking": (C.attacking(s.en_arch, s.en_timer, s.en_telegraph, s.en_guard, s.en_open,
                                 s.en_dash, s.en_armed, s.en_gun_t, s.en_move,
                                 s.en_trig, s.en_wind, s.en_hold)
                      & ~ghost).astype(F32),           # one NpcState: JUMP wins (raw.py)
        "is_invulnerable": (~C.vulnerable(s.en_guard, s.en_open)).astype(F32),
        "is_intangible": (ghost | s.en_under).astype(F32),     # in the air or underground
        "jumping": ghost.astype(F32),
        "height": jnp.minimum(height / S.TILE, S.HEIGHT_CLIP),
        "explodes_on_death": s.en_explode.astype(F32),
        "state_time": jnp.minimum(s.en_since / S.STATE_TIME_SCALE, 1.0),
        **_pending_beams(s, d),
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
        "fall_speed": s.pr_fall_speed / S.TILE, "fall_accel": s.pr_fall_accel / S.TILE,
        "curved": s.pr_curved.astype(F32), "homing": s.pr_homing.astype(F32),
        "explodes": s.pr_boom.astype(F32),
        "tca": t / S.TCA_HORIZON, "dca": dca,
    }
    rows = jnp.stack([cols.get(k, zero) for k in S.PROJECTILE_FEATURES], -1)
    return _sorted(rows, key, s.pr_alive, S.M_PROJECTILES)


def _hazards(s: State):
    """Creep, bomb and laser rows (in encode.py `_hazards`'s order), nearest edge first."""
    def table(cols, n):
        zero = jnp.zeros((n,), F32)
        return jnp.stack([jnp.broadcast_to(jnp.asarray(cols.get(k, zero), F32), (n,))
                          for k in S.HAZARD_FEATURES], -1)

    d = (s.cr_pos - s.pl_pos) / S.TILE
    r = s.cr_radius / S.TILE
    creep = table({"is_creep": 1.0, "dx": d[:, 0], "dy": d[:, 1], "radius": r,
                   "creep_hurts": s.cr_kind == C.CREEP_DAMAGE}, r.shape[0])
    creep_key = jnp.linalg.norm(d, axis=-1) - r

    db = (s.bm_pos - s.pl_pos) / S.TILE
    rb = jnp.full(s.bm_age.shape, S.BOMB_BLAST_RADIUS / S.TILE, F32)
    bombs = table({"is_bomb": 1.0, "dx": db[:, 0], "dy": db[:, 1], "radius": rb,
                   "age": jnp.minimum(s.bm_age / S.BOMB_AGE_SCALE, 1.0)}, rb.shape[0])
    bomb_key = jnp.linalg.norm(db, axis=-1) - rb

    dl = (s.lz_pos - s.pl_pos) / S.TILE
    rad = jnp.deg2rad(s.lz_ang)
    cos, sin = jnp.cos(rad), jnp.sin(rad)
    length, half = s.lz_len / S.TILE, s.lz_half / S.TILE
    t = jnp.clip(-(dl[:, 0] * cos + dl[:, 1] * sin), 0.0, length)
    lasers = table({"is_laser": 1.0, "dx": dl[:, 0], "dy": dl[:, 1], "cos": cos, "sin": sin,
                    "length": length, "radius": half,
                    "turn": jnp.clip(s.lz_rate / S.BEAM_TURN_SCALE, -S.BEAM_TURN_CLIP,
                                     S.BEAM_TURN_CLIP)}, half.shape[0])
    laser_key = jnp.hypot(dl[:, 0] + cos * t, dl[:, 1] + sin * t) - half

    return _sorted(jnp.concatenate([creep, bombs, lasers]),
                   jnp.concatenate([creep_key, bomb_key, laser_key]),
                   jnp.concatenate([s.cr_alive, s.bm_alive, s.lz_alive]), S.H_HAZARDS)


def _window(s: State) -> jax.Array:
    classes = jnp.zeros(s.tiles.shape + (len(S.TILE_CHANNELS),), F32)
    for code, ch in _TILE_CHANNEL.items():
        # .max, not .set: poop and fireplaces share the `shootable` channel.
        classes = classes.at[..., _CH[ch]].max((s.tiles == code).astype(F32))
    # Retracting spikes: down now, and the updates to the next flip once one has been seen
    # since the room began (bridge/tracks.py SpikeTimer).
    cyc = s.tiles == C.SPIKES_CYCLE
    t = s.frame - s.frame0 + s.spike_phase
    seen = t // S.SPIKE_PERIOD != s.spike_phase // S.SPIKE_PERIOD
    classes = classes.at[..., _CH["spikes_down"]].set(
        (cyc & ~C.spikes_up(s.frame, s.frame0, s.spike_phase)).astype(F32))
    classes = classes.at[..., _CH["spikes_flip"]].set(
        jnp.where(cyc & seen, 1.0 - (t % S.SPIKE_PERIOD) / S.SPIKE_PERIOD, 0.0))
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
    for i, name in enumerate(S.ROOM_SHAPES):
        f[f"shape_{name}"] = (s.room_shape == i + 1).astype(F32)
    f["is_clear"] = (~s.en_alive.any()).astype(F32)
    f["time_in_room"] = jnp.minimum(s.frame / S.ROOM_TIME_SCALE, 1.0)
    return jnp.stack([jnp.asarray(f[k], F32) for k in S.ROOM_FEATURES])


def observe(s: State) -> dict[str, jax.Array]:
    """One environment's observation; dict keys and shapes are `schema.OBS_SPEC`."""
    enemies, enemies_mask = _enemies(s)
    projectiles, projectiles_mask = _projectiles(s)
    hazards, hazards_mask = _hazards(s)
    return {
        "player": _player(s),
        "enemies": enemies.astype(F32), "enemies_mask": enemies_mask,
        "projectiles": projectiles.astype(F32), "projectiles_mask": projectiles_mask,
        "hazards": hazards.astype(F32), "hazards_mask": hazards_mask,
        "tiles": _window(s),
        "room": _room(s),
        "active_item": s.pl_active.astype(jnp.int32),
    }
