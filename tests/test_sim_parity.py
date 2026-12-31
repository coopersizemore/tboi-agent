"""The sim's observation must equal the real encoder's, field by field (SPEC §7, §11.2).

Each sim state is converted to the mod's raw message (`sim/raw.py`) and encoded by
`bridge.encode.Encoder`, the same code the live bridge and the BC dataset use. The
jitted `sim.obs.observe` must produce the same arrays. This checks units, relative
velocities, tca/dca, sort order, slot overflow and the tile window. Runs in WSL2/Linux.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

jax = pytest.importorskip("jax")
import jax.numpy as jnp  # noqa: E402

from bridge import schema as S  # noqa: E402
from bridge.encode import Encoder  # noqa: E402
from sim import config as C  # noqa: E402
from sim.env import reset, step  # noqa: E402
from sim.raw import to_raw, unbatch  # noqa: E402

ATOL = 1e-4


@pytest.fixture(autouse=True, scope="module")
def _fresh_jit_cache():
    """Drop compiled programs from earlier test modules (test_sim.py's): one pytest
    process with all of them hit WSL's memory-map limit (65530; "LLVM compilation
    error: Cannot allocate memory")."""
    jax.clear_caches()
    yield


def assert_parity(state, obs, where="", encoder=None):
    raw = to_raw(state)
    enc, info = (encoder or Encoder()).encode(raw, (int(state.prev_move), int(state.prev_shoot)))
    assert not info.grid_missing
    info.jumping = int(enc["enemies"][:, S.ENEMY_FEATURES.index("jumping")].sum())
    info.n_alive = len(raw["npcs"])
    info.n_lasers, info.n_bombs = len(raw["lasers"]), len(raw["bombs"])
    info.n_exploders = sum((n["type"], n["var"]) in S.EXPLODING_ENEMIES for n in raw["npcs"])
    info.n_segments = sum(bool(n.get("segment")) for n in raw["npcs"])
    info.n_under = sum(n.get("coll") == 0 and n.get("state") != C.NPC_STATE_JUMP
                       for n in raw["npcs"])
    info.n_homing = sum(bool(p["flags"] & S.PROJ_HOMING) for p in raw["projectiles"])
    info.n_curved = sum(bool(p["flags"] & S.PROJ_CURVED) for p in raw["projectiles"])
    info.n_proj = len(raw["projectiles"])
    info.n_pending = int(enc["enemies"][:, S.ENEMY_FEATURES.index("beam_pending")].sum())
    info.n_aimed = int(enc["enemies"][:, S.ENEMY_FEATURES.index("aim_pending")].sum())
    info.n_turning = int((enc["hazards"][:, S.HAZARD_FEATURES.index("turn")] != 0).sum())
    info.n_flip = int((enc["tiles"][..., S.TILE_CHANNELS.index("spikes_flip")] > 0).sum())
    info.n_down = int(enc["tiles"][..., S.TILE_CHANNELS.index("spikes_down")].sum())
    info.state_time = float(enc["enemies"][:, S.ENEMY_FEATURES.index("state_time")].max())
    for name in S.OBS_SPEC:
        a, b = np.asarray(obs[name]), enc[name]
        if a.dtype == bool or b.dtype == bool or name == "active_item":
            assert np.array_equal(a, b), f"{where} {name}"
        elif name in ("projectiles", "hazards"):
            a, b = _untie(a, name), _untie(b, name)
            if info.overflow.get(name):
                # Symmetric shots can tie across the cut-off; float32 and float64 keep
                # different ones. Compare the rows before the last tie group only.
                ka, kb = _keys(a, name), _keys(b, name)
                keep = (np.abs(ka - ka[-1]) >= 1e-3) & (np.abs(kb - kb[-1]) >= 1e-3)
                a, b = a[keep], b[keep]
            np.testing.assert_allclose(a, b, atol=ATOL, err_msg=f"{where} {name}")
        else:
            np.testing.assert_allclose(a, b, atol=ATOL, err_msg=f"{where} {name}")
    return info


def _keys(rows: np.ndarray, name: str) -> np.ndarray:
    """The encoder's sort key, recomputed from the rows."""
    if name == "hazards":           # nearest edge first (a laser's: its segment)
        hf = S.HAZARD_FEATURES
        dx, dy = rows[:, hf.index("dx")], rows[:, hf.index("dy")]
        cos, sin = rows[:, hf.index("cos")], rows[:, hf.index("sin")]
        t = np.clip(-(dx * cos + dy * sin), 0.0, rows[:, hf.index("length")])
        return np.hypot(dx + cos * t, dy + sin * t) - rows[:, hf.index("radius")]
    pf = S.PROJECTILE_FEATURES
    t = rows[:, pf.index("tca")] * S.TCA_HORIZON
    dist = np.hypot(rows[:, pf.index("dx")], rows[:, pf.index("dy")])
    return np.where(rows[:, pf.index("dca")] < S.THREAT_DCA, t, S.TCA_HORIZON + 1 + dist)


def _untie(rows: np.ndarray, name: str = "projectiles") -> np.ndarray:
    """Projectile (or hazard) rows with each run of equal sort keys put in a canonical order.

    Shots of a volley that is symmetric about the aim line are exactly as far from
    the player, and float32 (sim) and float64 (encoder) break such ties differently.
    The order inside a tie is arbitrary (entity sets are pooled), the order between
    keys is still checked.
    """
    key = _keys(rows, name)
    out, i = rows.copy(), 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and abs(key[j] - key[i]) < 1e-3:
            j += 1
        out[i:j] = rows[i:j][np.lexsort(np.round(rows[i:j], 3).T[::-1])]
        i = j
    return out


def rollout(cfg, n_envs=32, n_steps=40, seed=0, check_every=5):
    """Random-action rollouts; parity checked on every env every few steps. Returns infos.
    The encoder remembers what enemies and spikes did (schema v8), so each env has its own
    and sees every step, as in the game."""
    encoders = [Encoder() for _ in range(n_envs)]
    keys = jax.random.split(jax.random.PRNGKey(seed), n_envs)
    states, obs = jax.vmap(lambda k: reset(k, cfg))(keys)
    vstep = jax.jit(jax.vmap(step, in_axes=(0, 0, 0, None)), static_argnums=3)
    k = jax.random.PRNGKey(seed + 1)
    infos = []
    for t in range(n_steps):
        host, host_obs = jax.tree.map(np.asarray, (states, obs))
        for i in range(n_envs):
            if t % check_every == 0:
                infos.append(assert_parity(unbatch(host, i), {k: v[i] for k, v in host_obs.items()},
                                           f"env {i} step {t}", encoders[i]))
            else:
                encoders[i].encode(to_raw(unbatch(host, i)))
        k, km, ks, kk = jax.random.split(k, 4)
        acts = jnp.stack([jax.random.randint(km, (n_envs,), 0, S.N_MOVE),
                          jax.random.randint(ks, (n_envs,), 0, S.N_SHOOT)], -1)
        states, obs, *_ = vstep(states, acts, jax.random.split(kk, n_envs), cfg)
    return infos


def test_parity_default_rooms():
    rollout(C.SimConfig())


def test_parity_dense_rooms_with_many_enemies():
    rollout(C.SimConfig(n_enemies=(8, 16), rock_density=(0.15, 0.3), pit_density=(0.05, 0.1)),
            seed=7)


def test_parity_with_projectile_overflow():
    # Fast-firing shooters with slow shots: more live projectiles than the M=32 slots,
    # so the threat sort and truncation are compared against the encoder's.
    cfg = C.SimConfig(n_enemies=(12, 16), arch_probs=(0.0, 0.0, 1.0, 0.0), shot_period=(6.0, 10.0),
                      telegraph=(2.0, 4.0), proj_speed=(0.5, 2.0), hearts=(200, 200),
                      rock_density=(0.0, 0.0), pit_density=(0.0, 0.0))
    infos = rollout(cfg, n_envs=8, n_steps=30, seed=3)
    assert any(i.overflow.get("projectiles", 0) > 0 for i in infos)


def test_parity_poop_fires_and_spikes():
    # Dense obstacles, shot apart during the rollout (raw: poop/spikes grid cells with
    # States, fireplaces as type-33 entities the encoder marks `shootable`).
    cfg = C.SimConfig(poop_density=(0.1, 0.2), fire_density=(0.05, 0.1),
                      spike_density=(0.05, 0.1), rock_density=(0.0, 0.05))
    rollout(cfg, n_envs=16, n_steps=40, seed=5, check_every=4)


def test_parity_chargers_and_guards():
    cfg = C.SimConfig(n_enemies=(6, 12), arch_probs=(0.1, 0.1, 0.4, 0.0, 0.4),
                      guard_probs=(0.25, 0.25, 0.25, 0.25), shot_period=(10.0, 20.0),
                      guard_open=(5.0, 15.0), guard_closed=(5.0, 15.0))
    rollout(cfg, n_envs=16, n_steps=40, seed=21, check_every=4)


def test_parity_armed_movers_and_bosses():
    # Every mover armed, half of them bosses (big, 12-shot rings): attacking flags on
    # walkers, flyers and chargers, and crowded projectile rows.
    cfg = C.SimConfig(n_enemies=(4, 10), armed_prob=1.0, boss_prob=0.5,
                      shot_period=(10.0, 20.0), hop_rest=(2.0, 6.0))
    rollout(cfg, n_envs=16, n_steps=40, seed=13, check_every=4)


def test_parity_hoppers_in_the_air():
    # All hoppers, half of them intangible in the air: jumping, is_intangible, height.
    cfg = C.SimConfig(n_enemies=(4, 10), arch_probs=(0.0, 0.0, 0.0, 1.0), hop_ghost_prob=0.5,
                      hop_rest=(2.0, 6.0))
    infos = rollout(cfg, n_envs=16, n_steps=40, seed=11, check_every=3)
    assert sum(i.jumping for i in infos) > 20


def test_parity_spawned_enemies():
    # v1.19: children put out during the fight are new enemies to the encoder.
    cfg = C.SimConfig(n_enemies=(2, 4), spawner_prob=1.0, spawn_period=(4.0, 10.0),
                      split_room_prob=1.0, split_prob=0.5)
    infos = rollout(cfg, n_envs=16, n_steps=40, seed=17, check_every=4)
    assert max(i.n_alive for i in infos) > 6


@pytest.mark.parametrize("tile", [(1, 1), (13, 1), (1, 7), (13, 7), (7, 4)])
def test_parity_tile_window_at_room_edges(tile):
    s, _ = reset(jax.random.PRNGKey(5), C.SimConfig(door_prob=1.0, rock_density=(0.2, 0.2),
                                                    shape_probs=(1.0,) + (0.0,) * 7))
    tiles = s.tiles.at[tile[1], tile[0]].set(C.FLOOR)
    s = s._replace(tiles=tiles, pl_pos=jnp.array(tile, jnp.float32) * C.TILE + 7.0)
    from sim.env import path_hint
    from sim.obs import observe
    path, pdist = path_hint(s)
    s = s._replace(pl_path=path, pl_pdist=pdist)
    assert_parity(jax.tree.map(np.asarray, s), observe(s))


def test_raw_message_velocity_units():
    """The raw message uses the game's Velocity: player x0.5, NPCs and shots x1."""
    s, _ = reset(jax.random.PRNGKey(2), C.SimConfig(n_enemies=(1, 1), arch_probs=(1, 0, 0, 0)))
    s = s._replace(pl_vel=jnp.array([8.4, 0.0]), en_vel=s.en_vel.at[0].set(jnp.array([3.0, 0])))
    raw = to_raw(s)
    assert raw["player"]["vx"] == pytest.approx(4.2)
    assert raw["npcs"][0]["vx"] == pytest.approx(3.0)


def test_parity_large_and_l_rooms():
    # Every big layout, with wanderers and obstacles: the window over an L's cut-out
    # quarter (floor in the game's grid) and past a smaller room's grid (wall).
    cfg = C.SimConfig(shape_probs=(0.0, 0.15, 0.15, 0.1, 0.15, 0.15, 0.15, 0.15),
                      arch_probs=(0.3, 0.1, 0.2, 0.1, 0.1, 0.2), n_enemies=(4, 9),
                      rock_density=(0.05, 0.15))
    rollout(cfg, n_envs=24, n_steps=40, seed=31, check_every=4)


def test_raw_message_is_cropped_to_the_room_grid():
    cfg = C.SimConfig(shape_probs=(0.0, 1.0) + (0.0,) * 6, door_prob=1.0)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(4), 2))
    raw = to_raw(unbatch(s, 0))
    room = raw["room"]
    assert (room["w"], room["h"]) == (15, 16)
    assert len(room["grid"]["types"].split(",")) == 15 * 16
    assert sorted(d["idx"] for d in room["doors"]) == sorted(
        r * 15 + c for c, r in C.layout_tiles(4)[1])


def test_parity_creep_trails_and_puddles():
    # Many trail enemies and puddles: more blobs than the 8 hazard rows, recycled slots.
    cfg = C.SimConfig(creep_enemy_prob=0.8, puddle_prob=1.0, puddles=(3, 4), n_enemies=(4, 8),
                      arch_probs=(0.5, 0.0, 0.1, 0.1, 0.1, 0.2))
    rollout(cfg, n_envs=16, n_steps=40, seed=41, check_every=4)


def test_parity_boss_movesets():
    # Every enemy a boss with short base stretches: windups, slams (intangible, height),
    # dashes, bursts and summoned minions all pass through the raw message.
    cfg = C.SimConfig(n_enemies=(2, 6), boss_prob=1.0, boss_base_time=(4.0, 12.0),
                      boss_move_probs=(0.6, 0.6, 0.6, 0.6, 0.6, 0.6), hearts=(200, 200))
    infos = rollout(cfg, n_envs=16, n_steps=48, seed=41, check_every=3)
    assert sum(i.jumping for i in infos) > 10


def test_parity_lasers():
    # Laser shooters and armed lasers (thick, thin, on axes and aimed), and bosses with
    # the laser move: more beams than slots at times, sorted among creep.
    cfg = C.SimConfig(n_enemies=(3, 8), arch_probs=(0.2, 0.1, 0.5, 0.1, 0.0, 0.1),
                      laser_shooter_prob=1.0, laser_armed_prob=1.0, armed_prob=0.5,
                      telegraph=(2.0, 4.0), laser_telegraph=(2.0, 4.0), shot_period=(10.0, 20.0),
                      boss_prob=0.3, boss_move_probs=(0.2, 0.2, 0.2, 0.2, 1.0, 0.0),
                      boss_base_time=(4.0, 10.0), creep_enemy_prob=0.3, hearts=(200, 200),
                      rock_density=(0.05, 0.15))
    infos = rollout(cfg, n_envs=16, n_steps=40, seed=51, check_every=2)
    assert sum(i.n_lasers for i in infos) > 20


def test_parity_lines_of_timed_lasers():
    # Long charges, so that he moves away from the line, on axes and aimed.
    cfg = C.SimConfig(n_enemies=(3, 8), arch_probs=(0.3, 0.2, 0.5, 0.0, 0.0, 0.0),
                      laser_shooter_prob=1.0, laser_armed_prob=1.0, armed_prob=0.7,
                      laser_shown_prob=1.0, laser_telegraph=(10.0, 20.0),
                      shot_period=(25.0, 40.0), boss_prob=0.0, trig_prob=0.0, cling_prob=0.0,
                      hearts=(200, 200))
    infos = rollout(cfg, n_envs=16, n_steps=50, seed=53, check_every=2)
    assert sum(i.n_aimed for i in infos) > 30 and sum(i.n_pending for i in infos) > 30


def test_parity_beams_that_turn():
    # Crosses that spin, beams that follow him, still ones: the encoder works out how fast
    # each turns from one observation to the next.
    cfg = C.SimConfig(n_enemies=(2, 4), boss_prob=0.6, boss_base_time=(4.0, 20.0),
                      boss_move_probs=(0.0, 0.1, 0.0, 0.0, 1.0, 0.0), laser_armed_prob=0.5,
                      armed_prob=0.5, laser_telegraph=(4.0, 10.0), trig_prob=0.5,
                      trig_laser_prob=1.0, trig_rest=(4.0, 20.0), beam_spin_prob=0.6,
                      beam_follow_prob=0.6, beam_spin_life=(30.0, 60.0), hearts=(200, 200))
    infos = rollout(cfg, n_envs=16, n_steps=70, seed=57, check_every=2)
    assert sum(i.n_turning for i in infos) > 100
    assert sum(i.n_lasers for i in infos) > sum(i.n_turning for i in infos) + 50


def test_parity_bombs_and_exploders():
    cfg = C.SimConfig(n_enemies=(3, 8), arch_probs=(0.2, 0.3, 0.4, 0.1, 0.0, 0.0),
                      bomber_prob=1.0, laser_shooter_prob=0.0, laser_armed_prob=0.0,
                      armed_prob=0.5, telegraph=(2.0, 4.0), shot_period=(10.0, 20.0),
                      explode_prob=1.0, hearts=(200, 200))
    infos = rollout(cfg, n_envs=16, n_steps=40, seed=61, check_every=2)
    assert sum(i.n_bombs for i in infos) > 20
    assert sum(i.n_exploders for i in infos) > 0


def test_parity_lobbed_shots_and_hosts_kept_shut():
    cfg = C.SimConfig(n_enemies=(3, 8), arch_probs=(0.2, 0.0, 0.7, 0.1, 0.0, 0.0),
                      lob_prob=0.7, boss_lob_prob=0.7, guard_tear_hold=12.0,
                      guard_probs=(0.5, 0.0, 0.5, 0.0), laser_shooter_prob=0.0, trig_prob=0.0,
                      telegraph=(2.0, 4.0), shot_period=(10.0, 20.0), hearts=(200, 200))
    rollout(cfg, n_envs=16, n_steps=40, seed=67, check_every=2)
    # And the shots are there, marked as exploding, in what the encoder reads.
    s, o = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(67), 16))
    vstep = jax.jit(jax.vmap(step, in_axes=(0, 0, 0, None)), static_argnums=3)
    for i in range(20):
        s, o, *_ = vstep(s, jnp.zeros((16, 2), jnp.int32),
                         jax.random.split(jax.random.PRNGKey(i), 16), cfg)
    raw = [to_raw(unbatch(jax.tree.map(np.asarray, s), i)) for i in range(16)]
    marked = sum(bool(p["flags"] & S.PROJ_EXPLODES) for m in raw for p in m["projectiles"])
    assert marked == int((s.pr_boom & s.pr_alive).sum()) > 10
    col = S.PROJECTILE_FEATURES.index("explodes")
    assert float(o["projectiles"][..., col].sum()) == marked


def test_parity_homing_curving_and_segmented():
    cfg = C.SimConfig(n_enemies=(2, 6), arch_probs=(0.5, 0.1, 0.3, 0.0, 0.1, 0.0),
                      worm_prob=0.6, worm_burrow_prob=0.5, burrow_up=(5.0, 15.0),
                      burrow_down=(5.0, 15.0), orbit_prob=0.4, proj_homing_prob=0.4,
                      proj_curved_prob=0.5, boss_prob=0.2, telegraph=(2.0, 4.0),
                      shot_period=(8.0, 16.0), hearts=(200, 200))
    infos = rollout(cfg, n_envs=16, n_steps=40, seed=71, check_every=2)
    assert sum(i.n_segments for i in infos) > 50
    assert sum(i.n_homing for i in infos) > 20 and sum(i.n_curved for i in infos) > 20
    assert sum(i.n_under for i in infos) > 5


def test_parity_stomps():
    cfg = C.SimConfig(n_enemies=(1, 4), boss_prob=1.0, boss_base_time=(4.0, 10.0),
                      boss_move_probs=(0.0, 0.0, 0.0, 0.0, 0.0, 1.0), stomp_shadow=(6.0, 14.0),
                      stomp_land=(4.0, 8.0), hearts=(200, 200))
    infos = rollout(cfg, n_envs=12, n_steps=40, seed=81, check_every=2)
    assert sum(i.n_under for i in infos) > 10



def test_parity_dashers_and_ambushers():
    cfg = C.SimConfig(n_enemies=(2, 5), arch_probs=(0.0, 0.0, 0.0, 0.0, 1.0, 0.0),
                      ambush_prob=0.5, dasher_prob=0.8, ambush_hidden=(4.0, 10.0),
                      hearts=(200, 200))
    infos = rollout(cfg, n_envs=12, n_steps=40, seed=83, check_every=2)
    assert sum(i.n_under for i in infos) > 10


def test_parity_patrolling_bosses():
    cfg = C.SimConfig(n_enemies=(1, 3), boss_prob=1.0, boss_patrol_prob=1.0,
                      boss_base_time=(10.0, 30.0), hearts=(200, 200),
                      shape_probs=(0.3,) + (0.1,) * 7)
    rollout(cfg, n_envs=16, n_steps=40, seed=87, check_every=2)


def test_parity_procedural_volleys():
    cfg = C.SimConfig(n_enemies=(1, 3), boss_prob=1.0, boss_armed_prob=1.0, proc_boss_prob=1.0,
                      boss_base_time=(4.0, 10.0), hearts=(200, 200))
    infos = rollout(cfg, n_envs=12, n_steps=40, seed=85, check_every=2)
    assert sum(i.n_proj for i in infos) > 50


def test_parity_lakes_clingers_and_triggered_emitters():
    cfg = dataclasses.replace(C.SimConfig(), lake_prob=0.5, cling_prob=0.6, trig_prob=0.8,
                              explode_walker_prob=0.5)
    infos = rollout(cfg, n_steps=60, seed=14)
    assert sum(i.n_lasers for i in infos) > 5
    assert sum(i.n_exploders for i in infos) > 0


def test_parity_pending_beams_and_state_times():
    # Emitters with 1, 2 and 4 beams, wall-clingers with one, guards and hoppers: what they
    # were doing before the current step (bridge/tracks.py, mirrored by env.track).
    cfg = C.SimConfig(n_enemies=(3, 7), arch_probs=(0.3, 0.0, 0.3, 0.2, 0.0, 0.2),
                      trig_prob=1.0, trig_laser_prob=1.0, trig_beam_probs=(0.4, 0.3, 0.3),
                      trig_align=(60.0, 120.0), trig_rest=(4.0, 20.0), cling_prob=0.4,
                      cling_laser_prob=1.0, guard_probs=(0.4, 0.3, 0.3, 0.0),
                      guard_open=(5.0, 15.0), guard_closed=(5.0, 15.0), hearts=(200, 200),
                      worm_prob=0.0, orbit_prob=0.0)
    infos = rollout(cfg, n_envs=16, n_steps=60, seed=91, check_every=2)
    assert sum(i.n_pending for i in infos) > 100
    assert sum(i.n_lasers for i in infos) > 50
    assert max(i.state_time for i in infos) > 0.5


def test_parity_summoned_minions_start_fresh():
    # Minions take over dead enemies' slots: their state clocks start at 0.
    cfg = C.SimConfig(n_enemies=(3, 6), boss_prob=0.5, boss_base_time=(4.0, 10.0),
                      boss_move_probs=(0.0, 0.0, 0.0, 1.0, 0.0, 0.0), boss_summons=(6, 6),
                      enemy_hp=(1.0, 4.0), minion_hp=(1.0, 2.0), damage=(9.0, 10.0),
                      fire_delay=(3.0, 4.0), hearts=(200, 200))
    rollout(cfg, n_envs=16, n_steps=60, seed=93, check_every=2)


@pytest.mark.parametrize("wave", [0.0, 1.0])
def test_parity_retracting_spikes(wave):
    cfg = C.SimConfig(spike_cycle_prob=1.0, spike_wave_prob=wave, hearts=(200, 200),
                      explosive_prob=0.5, n_enemies=(1, 3))
    infos = rollout(cfg, n_envs=10, n_steps=75, seed=95, check_every=3)
    assert sum(i.n_flip for i in infos) > 100 and sum(i.n_down for i in infos) > 100
