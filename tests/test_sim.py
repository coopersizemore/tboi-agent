"""JAX room simulator: dynamics, jit/vmap safety, rewards (SPEC §11). Runs in WSL2/Linux."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

jax = pytest.importorskip("jax")
import jax.numpy as jnp  # noqa: E402

from agent import physics  # noqa: E402
from bridge import schema as S  # noqa: E402
from sim import config as C  # noqa: E402
from sim.env import engageable, path_hint, reset, step  # noqa: E402

OPEN = C.SimConfig(rock_density=(0.0, 0.0), pit_density=(0.0, 0.0), door_prob=0.0,
                   poop_density=(0.0, 0.0), fire_density=(0.0, 0.0), spike_density=(0.0, 0.0),
                   n_enemies=(1, 1), shape_probs=(1.0,) + (0.0,) * 7, shape_narrow_prob=0.0,
                   creep_enemy_prob=0.0, puddle_prob=0.0, armed_prob=0.0,
                   boss_armed_prob=0.0, laser_shooter_prob=0.0, bomber_prob=0.0,
                   explode_prob=0.0, reward_progress=0.0, reward_aimless=0.0,
                   worm_prob=0.0, orbit_prob=0.0, proj_curved_prob=0.0, boss_curved_prob=0.0,
                   proj_homing_prob=0.0, boss_homing_prob=0.0,
                   dasher_prob=0.0, ambush_prob=0.0,
                   proc_boss_prob=0.0, proc_prob=0.0,
                   lake_prob=0.0, cling_prob=0.0, trig_prob=0.0, explode_walker_prob=0.0,
                   spike_cycle_prob=0.0, explosive_prob=0.0,
                   guard_tear_hold=0.0, lob_prob=0.0, boss_lob_prob=0.0,
                   boss_beam_probs=(1.0, 0.0, 0.0), beam_follow_prob=0.0, beam_spin_prob=0.0,
                   boss_patrol_prob=0.0)
E = S.MOVE.index("E")
W = S.MOVE.index("W")


@pytest.fixture(autouse=True, scope="module")
def _fresh_jit_cache():
    """Drop compiled programs from earlier test modules: each sim config compiles its own
    step, and one pytest process with all of them hit WSL's memory-map limit (65530;
    "LLVM compilation error: Cannot allocate memory")."""
    jax.clear_caches()
    yield


def at(col: float, row: float):
    return jnp.array([col * C.TILE, row * C.TILE], jnp.float32)


def scene(enemies=(), player=(7, 4), tiles=None, **player_over):
    """An open 1x1 room with the player at tile `player` and the given enemies.

    enemies: dicts with col, row, arch and optional hp, speed, radius, timer, ...
    """
    s, _ = reset(jax.random.PRNGKey(0), OPEN)
    n = len(enemies)
    alive = np.arange(C.E_MAX) < n

    def col(name, default):
        v = np.full(C.E_MAX, default, np.float32)
        for i, e in enumerate(enemies):
            v[i] = e.get(name, default)
        return jnp.asarray(v)

    pos = np.zeros((C.E_MAX, 2), np.float32)
    for i, e in enumerate(enemies):
        pos[i] = (e["col"] * C.TILE, e["row"] * C.TILE)
    arch = col("arch", C.ARCH_CHASER).astype(jnp.int32)
    hp = col("hp", 10.0)
    t = s.tiles if tiles is None else jnp.asarray(tiles, jnp.int32)
    s = s._replace(
        tiles=t, spike_phase=jnp.zeros(t.shape, jnp.int32),
        tile_hp=jnp.where(t == C.POOP, C.POOP_HITS, jnp.where(t == C.FIRE, C.FIRE_HP, 0.0)),
        pl_pos=at(*player), pl_vel=jnp.zeros(2), pl_iframes=jnp.int32(0),
        pl_hearts=jnp.int32(6), pl_max_hearts=jnp.int32(6), pl_speed=jnp.float32(1.0),
        pl_fire_delay=jnp.float32(10.0), pl_shot_speed=jnp.float32(1.0),
        pl_range=jnp.float32(400.0), pl_damage=jnp.float32(3.5), pl_fire_cd=jnp.float32(0),
        en_alive=jnp.asarray(alive), en_arch=arch, en_pos=jnp.asarray(pos),
        en_vel=jnp.zeros((C.E_MAX, 2)), en_radius=col("radius", 13.0),
        en_hp=hp, en_max_hp=hp, en_speed=col("speed", 3.0),
        en_flying=arch == C.ARCH_FLY, en_timer=col("timer", 1000.0),
        en_period=col("period", 60.0), en_telegraph=col("telegraph", 12.0),
        en_proj_speed=col("proj_speed", 8.0),
        en_hop_left=jnp.zeros(C.E_MAX), en_hop_dur=col("hop_dur", 15.0),
        en_hop_range=col("hop_range", 100.0), en_aim_err=col("aim_err", 0.0),
        en_ghost=col("ghost", 0.0) > 0, en_hop_height=col("hop_height", 40.0),
        en_boss=col("boss", 0.0) > 0, en_champion=jnp.zeros(C.E_MAX, bool),
        en_n_shots=col("n_shots", 1.0).astype(jnp.int32), en_spread=col("spread", 0.3),
        en_ring=col("ring", 0.0) > 0, en_armed=col("armed", 0.0) > 0,
        en_gun_t=col("gun_t", 1000.0), en_gun_period=col("gun_period", 60.0),
        en_guard=col("guard", C.GUARD_NONE).astype(jnp.int32), en_open=col("open", 0.0) > 0,
        en_gtimer=col("gtimer", 0.0), en_gopen=col("gopen", 60.0),
        en_gclosed=col("gclosed", 60.0), en_gtrigger=col("gtrigger", 150.0),
        en_dir=jnp.tile(jnp.array([[1.0, 0.0]]), (C.E_MAX, 1)), en_dash=jnp.zeros(C.E_MAX),
        en_turn=col("turn", 1000.0), en_charge_speed=col("charge_speed", 8.0),
        en_align=col("align", 20.0), en_charge_range=col("charge_range", 400.0),
        en_creep=jnp.full(C.E_MAX, -1, jnp.int32),
        en_moves=col("moves", 0.0).astype(jnp.int32),
        en_move=jnp.zeros(C.E_MAX, jnp.int32), en_mnext=jnp.zeros(C.E_MAX, jnp.int32),
        en_mtimer=col("mtimer", 1000.0), en_mcount=jnp.zeros(C.E_MAX),
        en_summons=col("summons", 0.0).astype(jnp.int32),
        en_laser=col("laser", 0.0) > 0, en_lcard=col("lcard", 1.0) > 0,
        en_lhalf=col("lhalf", C.LASER_HALF_THICK),
        en_shown=col("shown", 0.0) > 0, en_locked=jnp.zeros(C.E_MAX, bool),
        en_bomber=col("bomber", 0.0) > 0,
        en_explode=col("explode", 0.0) > 0,
        en_parent=col("parent", -1.0).astype(jnp.int32),
        en_link=col("link", 0.0).astype(jnp.int32), en_gap=col("gap", 24.0),
        en_orbit=col("orbit", 0.0), en_ospeed=col("ospeed", 0.0),
        en_burrow=col("burrow", 0.0) > 0, en_under=col("under", 0.0) > 0,
        en_btimer=col("btimer", 1000.0),
        en_aimed=col("aimed", 0.0) > 0, en_ambush=col("ambush", 0.0) > 0,
        en_proc=col("proc", 0.0) > 0,
        en_trig=col("trig", 0.0) > 0, en_wind=jnp.zeros(C.E_MAX), en_wdur=col("wdur", 20.0),
        en_hold=jnp.zeros(C.E_MAX), en_tdir=jnp.zeros((C.E_MAX, 2)),
        en_beams=col("beams", 0.0).astype(jnp.int32),
        en_cling=col("cling", -1.0).astype(jnp.int32), en_crawl=col("crawl", 0.0) > 0,
        en_patrol=col("patrol", -1.0).astype(jnp.int32),
        en_split=col("split", 0.0).astype(jnp.int32), en_child_hp=col("child_hp", 5.0),
        en_spawn_gap=col("spawn_gap", 0.0), en_spawn_t=col("spawn_t", 0.0),
        pl_soul=jnp.int32(0), pl_radius=jnp.float32(C.PLAYER_RADIUS),
        room_hp=jnp.float32(hp[:n].sum()) if n else jnp.float32(1.0),
    )
    s = s._replace(**player_over)
    path, pdist = path_hint(s)
    return s._replace(pl_path=path, pl_pdist=pdist)


def run(s, actions, key=0, cfg=OPEN):
    """Step through `actions` [(move, shoot)]; returns final state and per-step outputs."""
    out = []
    k = jax.random.PRNGKey(key)
    for a in actions:
        k, sk = jax.random.split(k)
        s, obs, r, d, info = step(s, jnp.array(a, jnp.int32), sk, cfg)
        out.append((obs, float(r), bool(d), jax.tree.map(np.asarray, info)))
    return s, out


def open_tiles():
    t = np.full((C.ROOM_H, C.ROOM_W), C.FLOOR, np.int32)
    t[0, :] = t[-1, :] = t[:, 0] = t[:, -1] = C.WALL
    return t


def test_reset_and_step_are_jittable_and_vmappable():
    keys = jax.random.split(jax.random.PRNGKey(1), 8)
    states, obs = jax.vmap(lambda k: reset(k))(keys)
    acts = jnp.tile(jnp.array([[3, 2]], jnp.int32), (8, 1))
    states, obs, r, d, info = jax.vmap(step, in_axes=(0, 0, 0, None))(
        states, acts, keys, C.SimConfig())
    for name, (shape, dtype) in S.OBS_SPEC.items():
        assert obs[name].shape == (8, *shape), name
        assert obs[name].dtype == np.dtype(dtype), name
    assert r.shape == d.shape == (8,)
    assert set(info) == {"hits", "dealt", "cleared", "dead", "timeout", "blocked",
                         "aimless", "progress", "standoff"}


def test_reset_is_deterministic_and_varies_with_key():
    a, _ = reset(jax.random.PRNGKey(3))
    b, _ = reset(jax.random.PRNGKey(3))
    c, _ = reset(jax.random.PRNGKey(4))
    assert all(np.array_equal(x, y) for x, y in zip(a, b, strict=True))
    assert not np.array_equal(a.tiles, c.tiles) or not np.array_equal(a.en_pos, c.en_pos)


def test_reset_spawns_reachable_enemies_away_from_the_player():
    from sim import room as R
    for i in range(30):
        s, _ = reset(jax.random.PRNGKey(i), C.SimConfig(rock_density=(0.2, 0.3)))
        walk, _, _ = R.solid_masks(s.tiles)
        pc, pr = R.tile_of(s.pl_pos)
        reach = R.flood(jnp.zeros_like(walk).at[pr, pc].set(True), ~walk)
        assert s.tiles[pr, pc] == C.FLOOR
        for e in np.flatnonzero(s.en_alive):
            ec, er = (int(v) for v in R.tile_of(s.en_pos[e]))
            if not s.en_flying[e]:
                # Only a stationary shooter may stand across a pit lake (v1.14).
                assert reach[er, ec] or s.en_arch[e] == C.ARCH_SHOOTER, (i, e)
            assert not walk[er, ec] or s.en_flying[e]


def test_open_floor_movement_matches_the_fitted_model():
    s = scene(player=(2, 4))
    s2, _ = run(s, [(E, 0)] * 6)
    x, y = physics.predict(float(s.pl_pos[0]), float(s.pl_pos[1]), 0.0, 0.0, E, 1.0,
                           6 * S.DECISION_INTERVAL)[-1]
    assert float(s2.pl_pos[0]) == pytest.approx(x, abs=1e-3)
    assert float(s2.pl_pos[1]) == pytest.approx(y, abs=1e-3)


def test_steady_speed_is_4_2_times_movespeed_in_game_velocity():
    s, _ = run(scene(player=(2, 4), pl_speed=jnp.float32(1.2)), [(E, 0)] * 8)
    raw_vx = float(s.pl_vel[0]) * C.PLAYER_RAW_PER_WORLD
    assert raw_vx == pytest.approx(4.2 * 1.2, rel=0.02)


def test_walls_and_rocks_stop_the_player_flush():
    s, _ = run(scene(), [(W, 0)] * 60)
    assert float(s.pl_pos[0]) == pytest.approx(C.TILE / 2 + C.PLAYER_RADIUS, abs=0.01)
    assert float(s.pl_vel[0]) == 0.0

    tiles = open_tiles()
    tiles[4, 9] = C.ROCK
    s, _ = run(scene(tiles=tiles), [(E, 0)] * 30)
    assert float(s.pl_pos[0]) == pytest.approx(9 * C.TILE - C.TILE / 2 - C.PLAYER_RADIUS,
                                               abs=0.01)


def test_pits_stop_walkers_but_not_flyers():
    tiles = open_tiles()
    tiles[1:8, 5] = C.PIT   # a pit column between the player (col 2) and the enemies
    enemies = [dict(col=9, row=2, arch=C.ARCH_CHASER), dict(col=9, row=6, arch=C.ARCH_FLY)]
    s, _ = run(scene(enemies, player=(2, 4), tiles=tiles), [(0, 0)] * 40)
    assert float(s.en_pos[0, 0]) >= 6 * C.TILE - C.TILE / 2 + 13.0 - 0.01   # chaser held
    assert float(s.en_pos[1, 0]) < 5 * C.TILE                                # fly crossed


def test_tears_damage_and_kill_an_enemy_then_the_room_clears():
    s = scene([dict(col=11, row=4, arch=C.ARCH_SHOOTER, hp=7.0)])
    s, out = run(s, [(0, S.SHOOT.index("E"))] * 40)
    dealt = sum(float(o[3]["dealt"]) for o in out)
    assert dealt == pytest.approx(7.0)
    assert not bool(s.en_alive[0])
    last = next(i for i, o in enumerate(out) if o[2])
    assert out[last][3]["cleared"]
    # damage term (all room HP = reward_damage) + clear bonus + time
    assert sum(o[1] for o in out[:last + 1]) == pytest.approx(
        1.0 + 1.0 + (last + 1) * -0.001, abs=1e-4)
    assert out[last][0]["room"][S.ROOM_FEATURES.index("is_clear")] == 1.0


def test_fire_rate_follows_max_fire_delay():
    # Slow tears from the top row, so none reaches a wall within 30 updates.
    s = scene([dict(col=13, row=7, arch=C.ARCH_SHOOTER)], player=(2, 1),
              pl_fire_delay=jnp.float32(9.0), pl_shot_speed=jnp.float32(0.5))
    s, _ = run(s, [(0, S.SHOOT.index("S"))] * 15)
    assert int(s.te_alive.sum()) == 3          # one tear per MaxFireDelay + 1 updates


def test_rocks_stop_tears_but_pits_dont():
    for code, survives in ((C.ROCK, True), (C.PIT, False)):
        tiles = open_tiles()
        tiles[4, 9] = code
        s = scene([dict(col=11, row=4, arch=C.ARCH_SHOOTER, hp=3.0)], tiles=tiles)
        s, _ = run(s, [(0, S.SHOOT.index("E"))] * 20)
        assert bool(s.en_alive[0]) == survives, code


def test_contact_hit_costs_half_a_heart_then_iframes_protect():
    s = scene([dict(col=8, row=4, arch=C.ARCH_CHASER, speed=3.0)])
    s, out = run(s, [(0, 0)] * 20)
    hits = [int(o[3]["hits"]) for o in out]
    assert sum(hits) == 1
    i = hits.index(1)
    assert out[i][1] == pytest.approx(-1.0 - 0.001)
    assert int(s.pl_hearts) == 5
    assert out[i][0]["player"][S.PLAYER_FEATURES.index("iframes")] == pytest.approx(
        (C.IFRAMES_ON_HIT - 1) / S.IFRAME_SCALE, abs=0.02)


def test_shooter_telegraphs_before_firing_an_aimed_shot():
    s = scene([dict(col=7, row=1, arch=C.ARCH_SHOOTER, timer=30.0, telegraph=12.0,
                    proj_speed=3.0)])
    s, out = run(s, [(0, 0)] * 20)
    att = [bool(o[0]["enemies"][0, S.ENEMY_FEATURES.index("attacking")]) for o in out]
    shot = [bool(o[0]["projectiles_mask"].any()) for o in out]
    first_shot = shot.index(True)
    assert all(att[first_shot - 5:first_shot])      # >= 5 decision steps of warning
    assert not att[first_shot]                      # timer reset after the shot
    p = out[first_shot][0]["projectiles"][0]
    # Aimed straight down at the player: no sideways motion.
    assert abs(p[S.PROJECTILE_FEATURES.index("vx")]) < 1e-5
    assert p[S.PROJECTILE_FEATURES.index("vy")] > 0


def test_projectile_hit_and_death_end_the_episode():
    s = scene([dict(col=7, row=1, arch=C.ARCH_SHOOTER, timer=3.0)],
              pl_hearts=jnp.int32(1))
    s, out = run(s, [(0, 0)] * 30)
    end = next(i for i, o in enumerate(out) if o[2])
    assert out[end][3]["dead"] and out[end][3]["hits"] == 1
    assert out[end][1] == pytest.approx(-1.0 - 5.0 - 0.001)


def test_timeout_truncates():
    cfg = C.SimConfig(max_steps=5, rock_density=(0.0, 0.0), pit_density=(0.0, 0.0))
    s = scene([dict(col=13, row=7, arch=C.ARCH_SHOOTER)])
    _, out = run(s, [(0, 0)] * 5, cfg=cfg)
    assert [o[2] for o in out] == [False] * 4 + [True]
    assert out[-1][3]["timeout"]


def test_projectile_slots_fill_without_overwriting():
    enemies = [dict(col=1 + (i % 13), row=1 + (i // 13) * 6, arch=C.ARCH_SHOOTER,
                    timer=1.0 + i % 2, period=3.0, proj_speed=0.5) for i in range(16)]
    s, _ = run(scene(enemies, pl_iframes=jnp.int32(10_000)), [(0, 0)] * 12)
    assert int(s.pr_alive.sum()) == C.P_MAX


# --------------------------------------------------------------------------- hopper

H = C.ARCH_HOPPER
EF = S.ENEMY_FEATURES


def test_hopper_rests_then_hops_toward_the_player():
    s = scene([dict(col=11, row=4, arch=H, timer=4.0, period=20.0, hop_dur=15.0,
                    hop_range=100.0)], player=(2, 4))
    s, out = run(s, [(0, 0)] * 10)                    # hop: updates 4-18
    assert float(s.en_pos[0, 0]) == pytest.approx(11 * C.TILE - 100.0, abs=0.01)
    assert float(s.en_pos[0, 1]) == pytest.approx(4 * C.TILE, abs=0.01)
    vx = [o[0]["enemies"][0, EF.index("vx")] for o in out]
    assert vx[0] == 0.0 and min(vx) == pytest.approx(-100.0 / 15 / C.TILE, abs=1e-4)
    rest = float(s.en_pos[0, 0])
    s, _ = run(s, [(0, 0)] * 8)                       # resting: 16 of its 20 updates
    assert float(s.en_pos[0, 0]) == rest
    s, _ = run(s, [(0, 0)] * 4)                       # next hop has started
    assert float(s.en_pos[0, 0]) < rest


def test_plain_hop_hurts_on_contact():
    s = scene([dict(col=10, row=4, arch=H, timer=1.0, hop_range=200.0)])
    s, out = run(s, [(0, 0)] * 12)
    assert sum(int(o[3]["hits"]) for o in out) == 1
    assert all(o[0]["enemies"][0, EF.index("is_intangible")] == 0 for o in out)


def test_ghost_hopper_is_intangible_in_the_air_and_hurts_on_landing():
    s = scene([dict(col=10, row=4, arch=H, timer=1.0, hop_dur=16.0, hop_range=200.0,
                    ghost=1.0, hop_height=60.0)])
    s, out = run(s, [(0, 0)] * 12)
    hits = [int(o[3]["hits"]) for o in out]
    air = [bool(o[0]["enemies"][0, EF.index("jumping")]) for o in out]
    land = air.index(False, 1)                      # first step back on the ground
    assert sum(hits[:land]) == 0                    # passed over the player unharmed
    assert sum(hits[land:]) == 1                    # landed on the player
    mid = out[land // 2][0]["enemies"][0]
    assert mid[EF.index("is_intangible")] == 1.0
    assert 0.5 < mid[EF.index("height")] <= 60.0 / C.TILE
    assert out[land][0]["enemies"][0, EF.index("height")] == 0.0


def test_tears_pass_under_an_airborne_ghost():
    s = scene([dict(col=11, row=4, arch=H, timer=1.0, hop_dur=60.0, hop_range=20.0,
                    ghost=1.0, hp=10.0)], player=(3, 4), pl_range=jnp.float32(1000.0))
    s, _ = run(s, [(0, S.SHOOT.index("E"))] * 25)  # tears arrive while it's in the air
    assert float(s.en_hp[0]) == 10.0
    s, _ = run(s, [(0, S.SHOOT.index("E"))] * 15)  # landed: now they hit
    assert float(s.en_hp[0]) < 10.0


# --------------------------------------------------------------------------- randomized inputs

def test_soul_hearts_absorb_hits_first():
    s = scene([dict(col=8, row=4, arch=C.ARCH_CHASER)], pl_soul=jnp.int32(1),
              pl_hearts=jnp.int32(1))
    s, out = run(s, [(0, 0)] * 20)
    assert sum(int(o[3]["hits"]) for o in out) == 1
    assert int(s.pl_soul) == 0 and int(s.pl_hearts) == 1 and not any(o[2] for o in out)


def test_randomized_inputs_show_up_in_observations():
    keys = jax.random.split(jax.random.PRNGKey(0), 256)
    cfg = C.SimConfig(n_enemies=(4, 8), shot_period=(4.0, 8.0), telegraph=(1.0, 2.0))
    states, obs = jax.vmap(lambda k: reset(k, cfg))(keys)
    vstep = jax.vmap(step, in_axes=(0, 0, 0, None))
    for i in range(10):
        states, obs, *_ = vstep(states, jnp.zeros((256, 2), jnp.int32),
                                jax.random.split(jax.random.PRNGKey(i), 256), cfg)
    pf, ef, rf = S.PLAYER_FEATURES, S.ENEMY_FEATURES, S.ROOM_FEATURES
    p = np.asarray(obs["player"])
    assert 0.5 < p[:, pf.index("has_active")].mean() < 0.9
    assert (p[:, pf.index("soul")] > 0).mean() > 0.1
    e = np.asarray(obs["enemies"])[np.asarray(obs["enemies_mask"])]
    assert e[:, ef.index("is_boss")].any() and e[:, ef.index("is_champion")].any()
    pr = np.asarray(obs["projectiles"])[np.asarray(obs["projectiles_mask"])]
    assert len(pr) > 50 and pr[:, S.PROJECTILE_FEATURES.index("height")].std() > 0.1
    assert pr[:, S.PROJECTILE_FEATURES.index("curved")].any()
    assert (np.asarray(obs["room"])[:, rf.index("shape_1x1")] == 0).mean() > 0.15


# --------------------------------------------------------------------------- poop, fires, spikes

def test_poop_blocks_until_four_tears_break_it():
    tiles = open_tiles()
    tiles[4, 9] = C.POOP
    s = scene([dict(col=11, row=4, arch=C.ARCH_SHOOTER, hp=100.0)], tiles=tiles,
              pl_fire_delay=jnp.float32(9.0))
    # Tears fire every 10 updates and need ~6 to reach the poop: hits at updates 7, 17, 27, 37.
    s, _ = run(s, [(0, S.SHOOT.index("E"))] * 14)        # 28 updates: 3 hits, still standing
    assert int(s.tiles[4, 9]) == C.POOP and float(s.tile_hp[4, 9]) == 1.0
    assert float(s.en_hp[0]) == 100.0
    s, _ = run(s, [(0, S.SHOOT.index("E"))] * 16)        # 4th breaks it; then tears land
    assert int(s.tiles[4, 9]) == C.FLOOR
    assert float(s.en_hp[0]) < 100.0
    s, _ = run(s, [(E, 0)] * 15)                          # and the player walks through
    assert float(s.pl_pos[0]) > 9 * C.TILE


def test_fire_burns_on_contact_and_tears_put_it_out():
    tiles = open_tiles()
    tiles[4, 9] = C.FIRE
    s = scene([dict(col=13, row=1, arch=C.ARCH_SHOOTER)], tiles=tiles)
    s2, out = run(s, [(E, 0)] * 10)                       # walk into it
    assert sum(int(o[3]["hits"]) for o in out) == 1 and int(s2.pl_hearts) == 5
    s3, _ = run(s, [(0, S.SHOOT.index("E"))] * 12)        # 3.5 damage per tear vs 5 HP
    assert int(s3.tiles[4, 9]) == C.FLOOR


def test_spikes_cost_a_full_heart():
    tiles = open_tiles()
    tiles[4, 9] = C.SPIKES
    s = scene([dict(col=13, row=1, arch=C.ARCH_SHOOTER)], tiles=tiles)
    s, out = run(s, [(E, 0)] * 8)
    assert sum(int(o[3]["hits"]) for o in out) == 1
    assert int(s.pl_hearts) == 6 - C.SPIKE_DAMAGE


# --------------------------------------------------------------------------- volleys

def _first_volley(enemy, steps=4):
    s = scene([dict(col=7, row=1, arch=C.ARCH_SHOOTER, timer=2.0, proj_speed=2.0, **enemy)],
              pl_iframes=jnp.int32(1000))
    s, _ = run(s, [(0, 0)] * steps)
    alive = np.asarray(s.pr_alive)
    return np.asarray(s.pr_vel)[alive]


def test_spread_volley_fans_around_the_aim():
    v = _first_volley(dict(n_shots=3, spread=0.4))
    assert len(v) == 3
    ang = np.sort(np.arctan2(v[:, 1], v[:, 0]))
    np.testing.assert_allclose(ang, np.pi / 2 + np.array([-0.4, 0.0, 0.4]), atol=1e-4)
    np.testing.assert_allclose(np.linalg.norm(v, axis=1), 2.0, rtol=1e-5)


def test_ring_volley_is_evenly_spaced():
    v = _first_volley(dict(n_shots=6, ring=1.0))
    assert len(v) == 6
    ang = np.sort(np.mod(np.arctan2(v[:, 1], v[:, 0]) - np.pi / 2, 2 * np.pi))
    np.testing.assert_allclose(np.diff(ang), 2 * np.pi / 6, atol=1e-4)


# --------------------------------------------------------------------------- armed movers

def test_armed_chaser_shoots_while_it_walks():
    s = scene([dict(col=7, row=1, arch=C.ARCH_CHASER, speed=2.0, armed=1.0, gun_t=30.0,
                    telegraph=12.0, proj_speed=3.0)])
    s, out = run(s, [(0, 0)] * 20)
    att = [bool(o[0]["enemies"][0, S.ENEMY_FEATURES.index("attacking")]) for o in out]
    shot = [bool(o[0]["projectiles_mask"].any()) for o in out]
    first = shot.index(True)
    assert all(att[first - 5:first]) and not att[first]   # warned like a shooter
    assert _enemy_speed(s) > 1.0                           # and kept walking


def test_unarmed_chaser_never_shoots():
    s = scene([dict(col=7, row=1, arch=C.ARCH_CHASER, speed=2.0, gun_t=3.0)])
    s, out = run(s, [(0, 0)] * 20)
    assert not any(bool(o[0]["projectiles_mask"].any()) for o in out)


def test_armed_hopper_fires_a_ring_when_it_lands():
    s = scene([dict(col=7, row=1, arch=C.ARCH_HOPPER, armed=1.0, timer=2.0, hop_dur=8.0,
                    n_shots=8, ring=1.0, proj_speed=2.0, gun_t=1000.0)], player=(7, 6))
    s, out = run(s, [(0, 0)] * 3)
    assert not bool(s.pr_alive.any())                     # in the air: nothing yet
    s, out = run(s, [(0, 0)] * 6)
    assert int(s.pr_alive.sum()) == 8


def test_reset_rolls_armed_movers_and_big_armed_bosses():
    cfg = C.SimConfig(n_enemies=(16, 16), boss_prob=0.5, creep_enemy_prob=0.0,
                      boss_count_probs=(), boss_companion_probs=())   # rooms full of both
    states, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(4), 32))
    alive, arch = np.asarray(states.en_alive), np.asarray(states.en_arch)
    armed, boss = np.asarray(states.en_armed) & alive, np.asarray(states.en_boss) & alive
    movers = alive & (arch != C.ARCH_SHOOTER) & (arch != C.ARCH_WANDERER)
    assert not armed[alive & ~movers].any()
    assert 0.2 < armed[movers & ~boss].mean() < 0.4
    assert armed[movers & boss].mean() > 0.75
    r = np.asarray(states.en_radius)
    assert r[boss].min() >= 16.0 and r[boss].mean() > r[alive & ~boss].mean()
    n = np.asarray(states.en_n_shots)
    assert n.max() <= C.SHOTS_MAX and n[boss].max() > 8


# --------------------------------------------------------------------------- chargers

def _enemy_speed(s, i=0):
    return float(jnp.linalg.norm(s.en_vel[i]))


def test_charger_charges_along_the_line_until_a_wall():
    s = scene([dict(col=2, row=4, arch=C.ARCH_CHARGER, speed=2.0, timer=0.0, charge_speed=8.0,
                    hp=1000.0)], player=(7, 4))
    s, out = run(s, [(0, 0)])
    assert np.isclose(_enemy_speed(s), 8.0) and float(s.en_vel[0, 0]) > 0   # toward the player
    assert out[-1][0]["enemies"][0, S.ENEMY_FEATURES.index("attacking")] == 1.0
    # Out of the way: it keeps going to the east wall, stops and rests.
    s = s._replace(pl_pos=at(7, 1))
    s, out = run(s, [(0, 0)] * 29)          # 11 tiles at 8 per update: ~55 updates
    assert float(s.en_dash[0]) == 0.0 and float(s.en_pos[0, 0]) > 12 * C.TILE
    assert out[-1][0]["enemies"][0, S.ENEMY_FEATURES.index("attacking")] == 0.0


def test_charger_only_wanders_when_not_lined_up():
    s = scene([dict(col=2, row=1, arch=C.ARCH_CHARGER, speed=2.0, timer=0.0, charge_speed=8.0)],
              player=(7, 6))
    s, _ = run(s, [(0, 0)] * 3)
    assert float(s.en_dash[0]) == 0.0 and _enemy_speed(s) <= 2.0 + 1e-5


# --------------------------------------------------------------------------- guards

def _shoot_at_enemy(s, steps):
    return run(s, [(0, S.SHOOT.index("E"))] * steps)


def test_closed_guard_absorbs_tears_without_damage():
    s = scene([dict(col=10, row=4, arch=C.ARCH_SHOOTER, guard=C.GUARD_TIMED, open=0.0,
                    gtimer=1000.0, hp=10.0)])
    s, out = _shoot_at_enemy(s, 30)
    assert float(s.en_hp[0]) == 10.0 and int(s.te_alive.sum()) < 3        # tears absorbed
    assert out[-1][0]["enemies"][0, S.ENEMY_FEATURES.index("is_invulnerable")] == 1.0
    assert not bool(s.pr_alive.any())                                       # holds its fire


def test_timed_guard_opens_and_can_be_hurt():
    s = scene([dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0, guard=C.GUARD_TIMED,
                    open=0.0, gtimer=4.0, gopen=200.0, hp=100.0)])
    s, out = _shoot_at_enemy(s, 30)
    assert bool(s.en_open[0]) and float(s.en_hp[0]) < 100.0
    assert out[-1][0]["enemies"][0, S.ENEMY_FEATURES.index("is_invulnerable")] == 0.0


def test_near_guard_opens_when_the_player_comes_close_then_shoots():
    host = dict(col=10, row=4, arch=C.ARCH_SHOOTER, guard=C.GUARD_NEAR, gtrigger=150.0,
                gopen=60.0, timer=30.0, telegraph=8.0)
    s = scene([host], player=(2, 4))                                       # 320 units away
    s, out = run(s, [(0, 0)] * 20)
    assert not bool(s.en_open[0]) and not bool(s.pr_alive.any())
    s = s._replace(pl_pos=at(7, 4))                                        # 120 units
    s, out = run(s, [(0, 0)] * 8)
    assert bool(s.en_open[0]) and bool(s.pr_alive.any())                   # fires once open
    assert out[-1][0]["enemies"][0, S.ENEMY_FEATURES.index("attacking")] == 1.0
    s = s._replace(pl_pos=at(2, 4))
    s, _ = run(s, [(0, 0)] * 30)
    assert not bool(s.en_open[0])                                          # 60 updates, then shut


def test_unkillable_enemy_doesnt_block_the_clear():
    s = scene([dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0, hp=3.0),
               dict(col=7, row=1, arch=C.ARCH_CHASER, speed=0.0, guard=C.GUARD_NEVER, hp=50.0)])
    s = s._replace(room_hp=jnp.float32(3.0))
    s, out = _shoot_at_enemy(s, 20)
    assert any(o[3]["cleared"] for o in out) and not bool(s.en_alive.any())


def test_reset_rolls_chargers_and_guards():
    states, _ = jax.vmap(lambda k: reset(k))(jax.random.split(jax.random.PRNGKey(5), 256))
    alive = np.asarray(states.en_alive)
    arch, guard = np.asarray(states.en_arch)[alive], np.asarray(states.en_guard)[alive]
    assert (arch == C.ARCH_CHARGER).any()
    assert {C.GUARD_TIMED, C.GUARD_NEAR, C.GUARD_NEVER} <= set(guard.tolist())
    assert (arch[guard == C.GUARD_NEAR] == C.ARCH_SHOOTER).all()
    assert (np.asarray(states.en_guard)[:, 0] != C.GUARD_NEVER).all()      # one killable


def test_tears_into_a_closed_guard_cost_a_little_and_open_ones_dont():
    closed = scene([dict(col=10, row=4, arch=C.ARCH_SHOOTER, guard=C.GUARD_TIMED, open=0.0,
                         gtimer=1000.0, hp=10.0)])
    _, out = _shoot_at_enemy(closed, 30)
    blocked = sum(float(o[3]["blocked"]) for o in out)
    assert blocked >= 3
    assert sum(o[1] for o in out) == pytest.approx(
        30 * OPEN.reward_time + OPEN.reward_blocked * blocked, abs=1e-4)
    opened = scene([dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0, guard=C.GUARD_TIMED,
                         open=1.0, gtimer=1000.0, hp=1000.0)])
    _, out = _shoot_at_enemy(opened, 30)
    assert sum(float(o[3]["blocked"]) for o in out) == 0.0
    assert sum(o[1] for o in out) > 30 * OPEN.reward_time                  # damage pays


def test_corridor_room_is_a_connected_maze_with_hosts_far_off():
    from sim import room as R
    cfg = dataclasses.replace(OPEN, n_enemies=(3, 3), corridor_prob=1.0,
                              corridor_keep=(1.0, 1.0), corridor_host_prob=1.0,
                              pit_density=(0.2, 0.2))
    for i in range(6):
        s, _ = reset(jax.random.PRNGKey(i), cfg)
        t = np.asarray(s.tiles)
        inner = t[1:C.ROOM_H - 1, 1:C.ROOM_W - 1]
        assert (inner[1::2, 1::2] == C.ROCK).all()                # pillars
        assert not (t == C.PIT).any()
        # A perfect maze on 4 x 7 cells: 45 walls between cells, 27 carved; the tiles
        # just inside the (absent) doors are always cleared, so up to 4 fewer.
        assert 32 <= int((inner == C.ROCK).sum()) <= 18 + 18
        pc, pr = R.tile_of(s.pl_pos)
        start = np.zeros_like(t, bool)
        start[int(pr), int(pc)] = True
        reach = np.asarray(R.flood(jnp.asarray(start), jnp.asarray(t == C.FLOOR)))
        assert (reach == (t == C.FLOOR)).all()                    # every corridor connects
        alive = np.asarray(s.en_alive)
        assert (np.asarray(s.en_arch)[alive] == C.ARCH_SHOOTER).all()
        assert (np.asarray(s.en_guard)[alive] == C.GUARD_NEAR).all()
        for e in np.flatnonzero(alive):
            ec, er = (int(v) for v in R.tile_of(s.en_pos[e]))
            assert np.hypot(ec - int(pc), er - int(pr)) >= cfg.wanderer_far - 0.5


def test_corridors_and_hosts_only_in_1x1_rooms():
    cfg = C.SimConfig(shape_probs=only(6), corridor_prob=1.0, corridor_host_prob=1.0,
                      arch_probs=(1.0, 0, 0, 0, 0, 0), guard_probs=(1.0, 0, 0, 0),
                      rock_density=(0.0, 0.0))
    s, _ = reset(jax.random.PRNGKey(0), cfg)
    assert not (np.asarray(s.tiles) == C.ROCK).any()
    assert (np.asarray(s.en_arch)[np.asarray(s.en_alive)] == C.ARCH_CHASER).all()


# --------------------------------------------------------------------------- v1.4: room shapes

def only(shape):
    probs = [0.0] * len(C.LAYOUT_SHAPES)
    probs[C.LAYOUT_SHAPES.index(shape)] = 1.0
    return tuple(probs)


@pytest.mark.parametrize("shape", C.LAYOUT_SHAPES)
def test_reset_lays_out_each_room_shape(shape):
    from sim import room as R
    base, slots = C.layout_tiles(shape)
    h, w, cut = C.LAYOUTS[shape]
    cfg = C.SimConfig(shape_probs=only(shape), shape_narrow_prob=0.0, n_enemies=(5, 7),
                      rock_density=(0.1, 0.2))
    for i in range(6):
        s, _ = reset(jax.random.PRNGKey(i), cfg)
        t = np.asarray(s.tiles)
        assert t.shape == (C.GRID_H, C.GRID_W) and int(s.room_shape) == shape
        assert (t[h:, :] == C.OUTSIDE).all() and (t[:, w:] == C.OUTSIDE).all()
        assert ((t == C.VOID) == (base == C.VOID)).all()          # the L's quarter, exactly
        assert (t[base == C.WALL] != C.FLOOR).all()               # walls stay (or doors)
        doors = {(int(c), int(r)) for r, c in zip(*np.nonzero(t == C.DOOR), strict=True)}
        assert doors <= set(slots)
        pc, pr = R.tile_of(s.pl_pos)
        assert t[pr, pc] == C.FLOOR
        for e in np.flatnonzero(s.en_alive):
            ec, er = (int(v) for v in R.tile_of(s.en_pos[e]))
            assert t[er, ec] not in (C.VOID, C.OUTSIDE, C.WALL), (i, e)


def test_chaser_walks_around_the_corner_of_an_l_room():
    from sim import room as R
    tiles, _ = C.layout_tiles(9)          # LTL: top-left quarter cut out, inner corner (13, 7)
    s = scene([{"col": 20, "row": 3, "arch": C.ARCH_CHASER, "speed": 3.0}], player=(3, 11),
              tiles=tiles, pl_hearts=jnp.int32(99), pl_max_hearts=jnp.int32(99))
    walk = np.asarray(R.solid_masks(jnp.asarray(tiles))[0])
    line = np.linspace([20, 3], [3, 11], 60)        # the straight line crosses the inner wall
    assert any(walk[int(round(r)), int(round(c))] for c, r in line)
    d0 = float(jnp.linalg.norm(s.en_pos[0] - s.pl_pos))
    s2, _ = run(s, [(0, 0)] * 200)        # ~23 tiles of path at ~6 units per step
    d1 = float(jnp.linalg.norm(s2.en_pos[0] - s2.pl_pos))
    assert d0 > 17 * C.TILE and d1 < 1.5 * C.TILE


def test_chaser_finds_the_gap_in_a_wall_across_its_path():
    """Head-on into a wall, sliding gets nowhere: only the walking field leads around.
    (Around an L's corner, sliding along the wall gets a straight chaser there too.)"""
    tiles, _ = C.layout_tiles(8)
    tiles = tiles.copy()
    tiles[1:13, 9] = C.WALL                              # gap at rows 13-14
    s = scene([{"col": 15, "row": 5, "arch": C.ARCH_CHASER, "speed": 3.0}], player=(3, 5),
              tiles=tiles, pl_hearts=jnp.int32(99), pl_max_hearts=jnp.int32(99))
    s2, _ = run(s, [(0, 0)] * 200)
    assert float(jnp.linalg.norm(s2.en_pos[0] - s2.pl_pos)) < 1.5 * C.TILE


def test_walk_field_is_chebyshev_in_open_floor_and_detours_around_walls():
    from sim import room as R
    tiles, _ = C.layout_tiles(8)
    passable = ~R.solid_masks(jnp.asarray(tiles))[0]
    f = np.asarray(R.walk_field(passable, jnp.int32(5), jnp.int32(5)))
    assert f[5, 5] == 0 and f[5, 12] == 7 and f[12, 12] == 7 and f[0, 0] >= R.FAR
    t = np.asarray(tiles).copy()
    t[1:14, 9] = C.WALL                                 # a wall with a gap at row 14
    f = np.asarray(R.walk_field(~R.solid_masks(jnp.asarray(t))[0], jnp.int32(5), jnp.int32(5)))
    assert f[5, 12] > 7 + 10                            # around the bottom of the wall


def test_wanderer_walks_its_axis_and_never_charges():
    s = scene([{"col": 10, "row": 2, "arch": C.ARCH_WANDERER, "speed": 1.5, "turn": 1000.0}],
              player=(10, 6))                            # lined up below it
    s = s._replace(en_dir=s.en_dir.at[0].set(jnp.array([1.0, 0.0])))
    s2, _ = run(s, [(0, 0)] * 5)
    assert float(s2.en_dash[0]) == 0.0
    assert float(s2.en_pos[0, 0] - s.en_pos[0, 0]) == pytest.approx(1.5 * 10, abs=1e-3)
    assert float(s2.en_pos[0, 1]) == pytest.approx(float(s.en_pos[0, 1]))


def test_wanderers_spawn_far_and_big_rooms_get_more_enemies():
    from sim import room as R
    cfg = C.SimConfig(shape_probs=only(8), arch_probs=(0, 0, 0, 0, 0, 1.0),
                      n_enemies=(2, 2), extra_enemies_big=(3, 3), worm_prob=0.0,
                      orbit_prob=0.0, boss_prob=0.0)   # a boss room has fewer
    for i in range(6):
        s, _ = reset(jax.random.PRNGKey(i), cfg)
        assert int(s.en_alive.sum()) == 5
        pc, pr = (int(v) for v in R.tile_of(s.pl_pos))
        for e in np.flatnonzero(s.en_alive):
            ec, er = (int(v) for v in R.tile_of(s.en_pos[e]))
            assert np.hypot(ec - pc, er - pr) >= cfg.wanderer_far - 0.5


# --------------------------------------------------------------------------- creep

def with_creep(s, blobs, slow=0.5):
    """Put creep blobs [(col, row, radius, kind)] in a scene."""
    n = len(blobs)
    pos = np.zeros((C.C_MAX, 2), np.float32)
    rad = np.zeros(C.C_MAX, np.float32)
    kind = np.zeros(C.C_MAX, np.int32)
    for i, (c, r, rr, k) in enumerate(blobs):
        pos[i], rad[i], kind[i] = (c * C.TILE, r * C.TILE), rr, k
    return s._replace(cr_alive=jnp.arange(C.C_MAX) < n, cr_pos=jnp.asarray(pos),
                      cr_radius=jnp.asarray(rad), cr_life=jnp.full(C.C_MAX, 1e6, jnp.float32),
                      cr_kind=jnp.asarray(kind), creep_slow=jnp.float32(slow))


def test_damaging_creep_hurts_through_invincibility_windows():
    s = with_creep(scene(player=(7, 4)), [(7, 4, 30.0, C.CREEP_DAMAGE)])
    s2, out = run(s, [(0, 0)] * 40)                     # 80 updates: hit, 60 iframes, hit
    assert sum(int(o[3]["hits"]) for o in out) == 2
    s3, out = run(with_creep(scene(player=(2, 4)), [(7, 4, 30.0, C.CREEP_DAMAGE)]), [(0, 0)] * 40)
    assert sum(int(o[3]["hits"]) for o in out) == 0     # off the creep: nothing


def test_slowing_creep_lowers_top_speed():
    free, _ = run(scene(player=(2, 4)), [(E, 0)] * 8)
    slowed, _ = run(with_creep(scene(player=(2, 4)), [(c, 4, 25.0, C.CREEP_SLOW)
                                                      for c in range(2, 13)], slow=0.5),
                    [(E, 0)] * 8)
    v_free, v_slow = abs(float(free.pl_vel[0])), abs(float(slowed.pl_vel[0]))
    assert v_slow == pytest.approx(0.5 * v_free, rel=0.05)


def test_slippery_creep_keeps_speed_but_slides():
    # A 2x2 room: on low friction the run-up to full speed is long (~14-update time constant).
    big = C.layout_tiles(8)[0]
    blobs = [(c, 4, 25.0, C.CREEP_SLIP) for c in range(1, 27)]
    free, _ = run(scene(player=(2, 4), tiles=big), [(E, 0)] * 40)
    slip, _ = run(with_creep(scene(player=(2, 4), tiles=big), blobs), [(E, 0)] * 40)
    assert abs(float(slip.pl_vel[0])) == pytest.approx(abs(float(free.pl_vel[0])), rel=0.05)
    stop_free, _ = run(free, [(0, 0)] * 10)              # let go: it stops much later on creep
    stop_slip, _ = run(slip, [(0, 0)] * 10)
    assert float(stop_slip.pl_pos[0] - slip.pl_pos[0]) > 2 * float(stop_free.pl_pos[0]
                                                                     - free.pl_pos[0])


def test_trail_enemy_leaves_creep_that_dries_up():
    s = scene([{"col": 10, "row": 4, "arch": C.ARCH_CHASER, "speed": 3.0}], player=(2, 4))
    s = s._replace(en_creep=s.en_creep.at[0].set(C.CREEP_SLOW), en_creep_cd=jnp.zeros(C.E_MAX),
                   en_creep_size=jnp.full(C.E_MAX, 12.0))
    s = s._replace(en_creep=jnp.where(jnp.arange(C.E_MAX) == 0, s.en_creep, -1))
    s2, _ = run(s, [(0, 0)] * 6)                       # 12 updates: blobs every 6
    assert int(s2.cr_alive.sum()) == 2 and (np.asarray(s2.cr_kind)[np.asarray(s2.cr_alive)]
                                            == C.CREEP_SLOW).all()
    import dataclasses
    # 5-update blobs: at most one left
    s3, _ = run(s, [(0, 0)] * 6, cfg=dataclasses.replace(OPEN, creep_life=(5.0, 5.0)))
    assert int(s3.cr_alive.sum()) <= 1


def test_reset_rolls_trails_and_puddles():
    cfg = C.SimConfig(creep_enemy_prob=1.0, puddle_prob=1.0, puddles=(2, 2),
                      arch_probs=(1.0, 0, 0, 0, 0, 0), shape_probs=(1.0,) + (0.0,) * 7)
    s, obs = reset(jax.random.PRNGKey(0), cfg)
    assert int(s.cr_alive.sum()) == 2
    assert (np.asarray(s.en_creep)[np.asarray(s.en_alive)] >= 0).all()
    assert int(np.asarray(obs["hazards_mask"]).sum()) == 2


# --------------------------------------------------------------------------- boss moves (v1.7)

def _boss(**kw):
    e = {"col": 3, "row": 4, "arch": C.ARCH_CHASER, "speed": 0.0, "boss": 1.0, "radius": 20.0,
         "hp": 200.0, "mtimer": 1.0, "telegraph": 4.0, "hop_dur": 20.0, "hop_range": 450.0,
         "aim_err": 0.0, "hop_height": 50.0}
    e.update(kw)
    return e


def _feat(obs, name, row=0):
    return float(obs["enemies"][row, S.ENEMY_FEATURES.index(name)])


def test_boss_winds_up_then_slams_onto_the_player_and_lands_with_a_ring():
    s = scene([_boss(moves=1, ghost=1.0, armed=1.0, n_shots=1)], player=(11, 4))
    s, out = run(s, [(0, 0)] * 14)
    att = [_feat(o[0], "attacking") for o in out]
    air = [_feat(o[0], "is_intangible") for o in out]
    assert att[0] == 1.0 and air[0] == 0.0                 # winding up on the ground
    assert sum(air) >= 8                                    # ~20 updates in the air
    assert max(_feat(o[0], "height") for o in out) > 0
    # Landed on the (still) player: a hit, and a ring of at least SLAM_RING_MIN shots.
    assert np.linalg.norm(np.asarray(s.en_pos[0] - s.pl_pos)) < 30
    assert sum(o[3]["hits"] for o in out) >= 1
    assert int(s.en_move[0]) == C.MOVE_BASE
    # A slam that falls short (range 160 of 320): a ring of SLAM_RING_MIN around it.
    s = scene([_boss(moves=1, ghost=1.0, armed=1.0, n_shots=1, hop_range=160.0)],
              player=(11, 4))
    s, out = run(s, [(0, 0)] * 14)
    assert abs(float(s.en_pos[0, 0]) - 7 * C.TILE) < 5
    assert max(int(np.asarray(o[0]["projectiles_mask"]).sum()) for o in out) == C.SLAM_RING_MIN


def test_tears_pass_under_a_slamming_boss():
    s = scene([_boss(moves=1, ghost=1.0, col=7, hop_dur=60.0, hop_range=1.0)], player=(11, 4))
    s, _ = run(s, [(0, 0)] * 3)                             # windup done, in the air
    assert int(s.en_move[0]) == C.MOVE_SLAM
    hp0 = float(s.en_hp[0])
    s, _ = run(s, [(0, S.SHOOT.index("W"))] * 8)
    assert float(s.en_hp[0]) == hp0


def test_boss_dash_goes_straight_at_the_player_off_axis():
    s = scene([_boss(moves=2, charge_speed=10.0)], player=(11, 7))
    p0 = np.asarray(s.en_pos[0])
    s, out = run(s, [(0, 0)] * 5)
    d = np.asarray(s.en_pos[0]) - p0
    to_p = np.asarray(s.pl_pos) - p0
    cos = d @ to_p / (np.linalg.norm(d) * np.linalg.norm(to_p))
    assert np.linalg.norm(d) > 40 and cos > 0.98           # diagonal, not along an axis
    assert any(_feat(o[0], "attacking") for o in out[2:])


def test_boss_burst_fires_volleys_standing_still():
    s = scene([_boss(moves=4, armed=1.0, n_shots=3, spread=0.3)], player=(11, 4))
    p0 = np.asarray(s.en_pos[0])
    import dataclasses
    cfg = dataclasses.replace(OPEN, boss_burst_volleys=(3, 3), boss_burst_gap=(6.0, 6.0),
                              boss_base_time=(1000.0, 1000.0))
    s, out = run(s, [(0, 0)] * 14, cfg=cfg)
    assert np.allclose(np.asarray(s.en_pos[0]), p0)
    shots = [int(np.asarray(o[0]["projectiles_mask"]).sum()) for o in out]
    assert max(shots) == 9                                  # 3 volleys of 3
    assert int(s.en_move[0]) == C.MOVE_BASE


def test_boss_summons_minions_that_must_die_for_the_clear():
    s = scene([_boss(moves=8, summons=2)], player=(11, 4))
    import dataclasses
    cfg = dataclasses.replace(OPEN, boss_summon_n=(3, 3), boss_base_time=(2.0, 2.0))
    s, _ = run(s, [(0, 0)] * 12, cfg=cfg)
    alive = np.asarray(s.en_alive)
    assert alive.sum() == 3                                 # the budget allows only 2
    assert not np.asarray(s.en_boss)[1:3].any() and int(s.en_summons[0]) == 0
    s = s._replace(en_alive=s.en_alive.at[0].set(False))      # the boss dies
    _, out = run(s, [(0, 0)])
    assert not out[-1][3]["cleared"]
    s = s._replace(en_alive=jnp.zeros(C.E_MAX, bool))
    _, out = run(s, [(0, 0)])
    assert out[-1][3]["cleared"]


def test_reset_gives_every_boss_a_move_and_bursts_only_to_armed_ones():
    cfg = C.SimConfig(boss_prob=1.0, n_enemies=(16, 16), boss_armed_prob=0.5,
                      boss_count_probs=(), boss_companion_probs=())   # every enemy a boss
    ss, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(0), 16))
    moves, armed = np.asarray(ss.en_moves), np.asarray(ss.en_armed)
    shooter = np.asarray(ss.en_arch) == C.ARCH_SHOOTER
    assert (moves > 0).all()
    assert not ((moves & 4) > 0)[~armed & ~shooter].any()
    for i, m in enumerate(C.BOSS_MOVES):
        assert ((moves >> i) & 1).any(), m
    slams = (moves & 1) > 0
    assert np.asarray(ss.en_ghost)[slams].all()
    cfg0 = C.SimConfig(boss_prob=0.0)
    s0, _ = reset(jax.random.PRNGKey(1), cfg0)
    assert (np.asarray(s0.en_moves) == 0).all()


# --------------------------------------------------------------------------- v1.9

def test_laser_enemy_fires_a_laser_to_the_wall_that_hits_the_player():
    # A laser shooter two rows above the player's row, firing on axes: the beam runs
    # along the axis nearest the player (down here) to the bottom wall.
    s = scene([{"col": 7, "row": 1, "arch": C.ARCH_SHOOTER, "timer": 1.0, "laser": 1}],
              player=(7, 5))
    s, out = run(s, [(0, 0)] * 2)
    assert bool(np.asarray(s.lz_alive).any())
    i = int(np.argmax(np.asarray(s.lz_alive)))
    assert float(s.lz_ang[i]) == pytest.approx(90.0)
    # From row 1 to the bottom wall (row 8) plus the overshoot, within a ray step.
    end = float(s.lz_pos[i, 1]) + float(s.lz_len[i])
    assert 7 * C.TILE - C.TILE / 2 <= end <= 8 * C.TILE + C.LASER_OVERSHOOT
    assert sum(int(o[3]["hits"]) for o in out) >= 1
    assert int(s.pl_hearts) < 6
    assert not bool(np.asarray(s.pr_alive).any())     # a laser instead of shots


def test_laser_passes_over_rocks_and_misses_a_player_off_the_beam():
    t = open_tiles()
    t[3, 7] = C.ROCK
    s = scene([{"col": 7, "row": 1, "arch": C.ARCH_SHOOTER, "timer": 1.0, "laser": 1,
                "lhalf": C.LASER_HALF_THIN}], player=(9, 5), tiles=t)
    s = s._replace(pl_pos=at(7, 5) + jnp.array([30.0, 0.0]))     # off the thin beam
    s, out = run(s, [(0, 0)] * 2)
    i = int(np.argmax(np.asarray(s.lz_alive)))
    assert float(s.lz_len[i]) > 5 * C.TILE                          # not stopped by the rock
    assert sum(int(o[3]["hits"]) for o in out) == 0


def test_laser_expires():
    s = scene([{"col": 7, "row": 1, "arch": C.ARCH_SHOOTER, "timer": 1.0, "laser": 1}],
              player=(2, 6))
    s, _ = run(s, [(0, 0)] * 30, cfg=dataclasses.replace(OPEN, laser_time=(10.0, 10.0)))
    assert not bool(np.asarray(s.lz_alive).any())


def _aimer(**over):
    """An enemy that aims a thin laser at the player, off both axes, after 12 updates."""
    return {"col": 3, "row": 2, "arch": C.ARCH_SHOOTER, "timer": 13.0, "telegraph": 12.0,
            "laser": 1, "lcard": 0, "lhalf": C.LASER_HALF_THIN, "period": 100.0, **over}


LOCK = dataclasses.replace(OPEN, laser_flash_prob=0.0)


def _hits(out):
    return sum(int(o[3]["hits"]) for o in out)


def test_an_aimed_laser_goes_where_he_stood_when_the_charge_began():
    s, out = run(scene([_aimer()], player=(9, 5)), [(E, 0)] * 8, cfg=LOCK)
    i = int(np.argmax(np.asarray(s.lz_alive)))
    assert bool(s.lz_alive[i])
    want = np.degrees(np.arctan2(3, 6))                    # at (9, 5), where he was
    assert float(s.lz_ang[i]) == pytest.approx(want, abs=1.5)


@pytest.mark.parametrize("kind", ["shooter", "armed", "boss"])
def test_he_can_step_off_an_aimed_laser_but_not_stand_in_it(kind):
    n = S.MOVE.index("NE")
    enemy = {"shooter": _aimer(),
             "armed": _aimer(arch=C.ARCH_WANDERER, armed=1, gun_t=13.0, speed=0.0, timer=1000.0),
             "boss": _aimer(arch=C.ARCH_CHASER, boss=1, speed=0.0, timer=1000.0, hp=500.0,
                            mtimer=1.0, moves=1 << C.BOSS_MOVES.index(C.MOVE_LASER))}[kind]
    for move, hit in ((0, True), (n, False)):
        s, out = run(scene([enemy], player=(9, 5)), [(move, 0)] * 8, cfg=LOCK)
        assert (_hits(out) > 0) == hit
    # As up to v1.19, aimed at the moment of firing: stepping aside is no use.
    old = dataclasses.replace(LOCK, laser_lock=False)
    _, out = run(scene([enemy], player=(9, 5)), [(n, 0)] * 8, cfg=old)
    assert _hits(out) > 0


def test_who_charges_a_laser_stands_still():
    s = scene([_aimer(arch=C.ARCH_CHASER, armed=1, gun_t=13.0, timer=1000.0, speed=3.0)],
              player=(9, 5))
    s, _ = run(s, [(0, 0)] * 2, cfg=LOCK)
    here = np.asarray(s.en_pos[0])
    s, _ = run(s, [(0, 0)] * 3, cfg=LOCK)
    assert bool(s.en_locked[0]) and np.allclose(np.asarray(s.en_pos[0]), here)


def test_a_second_laser_aims_anew():
    s, _ = run(scene([_aimer(period=30.0)], player=(9, 5)), [(0, 0)] * 8, cfg=LOCK)
    s = s._replace(pl_pos=at(3, 7), lz_alive=jnp.zeros_like(s.lz_alive))
    for _ in range(20):
        s, _ = run(s, [(0, 0)], cfg=LOCK)
        if np.asarray(s.lz_alive).any():
            break
    i = int(np.argmax(np.asarray(s.lz_alive)))
    assert float(s.lz_ang[i]) == pytest.approx(90.0, abs=1.0)


def test_the_observation_shows_a_fixed_line_until_the_beam_is_out():
    f = S.ENEMY_FEATURES.index
    for shown, lcard, group in ((1, 0, "aim"), (1, 1, "beam"), (0, 0, None)):
        s, out = run(scene([_aimer(shown=shown, lcard=lcard)], player=(9, 5)), [(E, 0)] * 8,
                     cfg=LOCK)
        rows = [np.asarray(o[0]["enemies"][0]) for o in out]
        for name in ("aim", "beam"):
            seen = [bool(r[f(f"{name}_pending")]) for r in rows]
            assert seen == ([True] * 6 + [False] * 2 if name == group else [False] * 8)
        if group == "aim":
            r = rows[4]
            assert np.degrees(np.arctan2(r[f("aim_sin")], r[f("aim_cos")])) == pytest.approx(
                np.degrees(np.arctan2(3, 6)), abs=2.5)


def test_some_aimed_beams_are_only_a_flash():
    cfg = dataclasses.replace(OPEN, laser_flash_prob=1.0, laser_time=(20.0, 20.0))
    for lcard, life in ((0, 4.0), (1, 20.0)):
        s, _ = run(scene([_aimer(timer=2.0, lcard=lcard)], player=(9, 5)), [(0, 0)], cfg=cfg)
        assert np.asarray(s.lz_alive).any()
        assert 0 < float(np.asarray(s.lz_life).max()) <= life
        assert lcard == 0 or float(np.asarray(s.lz_life).max()) > 10


def test_reset_gives_lines_only_to_those_whose_charge_shows():
    cfg = C.SimConfig(laser_shooter_prob=1.0, laser_armed_prob=1.0, armed_prob=0.6)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(5), 128))
    alive = np.asarray(s.en_alive)
    laser = np.asarray(s.en_laser) & alive
    shown = np.asarray(s.en_shown) & laser           # reused slots keep the flag
    arch = np.asarray(s.en_arch)
    assert shown.sum() > 50 and (laser & ~shown).any()
    assert not (laser & (arch == C.ARCH_HOPPER)).any()
    assert not (shown & ((arch == C.ARCH_CHARGER) | np.asarray(s.en_explode)
                         | (np.asarray(s.en_guard) == C.GUARD_NEAR))).any()


def _beams(s):
    i = np.flatnonzero(np.asarray(s.lz_alive))
    return i, np.asarray(s.lz_ang)[i]


def _turned(a, b):
    return (np.asarray(b) - np.asarray(a) + 180.0) % 360.0 - 180.0


SPIN = dataclasses.replace(OPEN, boss_beam_probs=(0.0, 0.0, 1.0), beam_spin_turn=(2.0, 2.0),
                           beam_spin_still=(6.0, 6.0), beam_spin_life=(60.0, 60.0),
                           boss_base_time=(1e3, 1e3))


def _laser_boss(**over):
    return {"col": 7, "row": 4, "arch": C.ARCH_SHOOTER, "boss": 1, "hp": 1e4, "mtimer": 1.0,
            "telegraph": 2.0, "moves": 1 << C.BOSS_MOVES.index(C.MOVE_LASER), **over}


def test_a_boss_cross_stands_still_and_then_spins_steadily():
    s = scene([_laser_boss()], player=(1, 1), pl_iframes=jnp.int32(10_000))
    first = seen = None
    turn_seen, f = [], S.HAZARD_FEATURES.index("turn")
    for t in range(45):
        s, out = run(s, [(0, 0)], key=t, cfg=SPIN)
        i, ang = _beams(s)
        if first is None and len(i):
            first = seen = ang
            assert len(i) == 4
            assert sorted(np.round(_turned(ang[0], ang)) % 360) == [0, 90, 180, 270]
            assert np.round(ang[0]) % 45 == 0
        elif first is not None and len(i):
            step_ = _turned(seen, ang)
            assert np.ptp(step_) < 1e-3                      # all the same way
            row = np.asarray(out[0][0]["hazards"])
            lasers = row[row[:, S.HAZARD_FEATURES.index("is_laser")] > 0]
            np.testing.assert_allclose(lasers[:, f], step_[0] / 2 / S.BEAM_TURN_SCALE, atol=1e-3)
            turn_seen.append(step_[0])
            seen = ang
    turn_seen = np.array(turn_seen)
    assert (turn_seen[:2] == 0).all()                        # still at first
    assert np.allclose(np.abs(turn_seen[5:]), 4.0, atol=1e-3) and np.ptp(turn_seen[5:]) < 1e-3
    assert 24 <= len(turn_seen) + 1 <= 31                    # gone after 60 updates


def test_a_spinning_beam_reaches_the_wall_wherever_it_points():
    s = scene([_laser_boss()], player=(1, 1), pl_iframes=jnp.int32(10_000))
    for t in range(24):
        s, _ = run(s, [(0, 0)], key=t, cfg=SPIN)
        for i in _beams(s)[0]:
            a = np.radians(float(s.lz_ang[i]))
            end = np.asarray(s.lz_pos[i]) + float(s.lz_len[i]) * np.array([np.cos(a), np.sin(a)])
            gaps = [end[0], 14 * C.TILE - end[0], end[1], 8 * C.TILE - end[1]]
            assert min(gaps) < C.TILE / 2 + 1 and min(gaps) > -C.TILE


def test_a_beam_turns_after_him_no_faster_than_it_can_and_then_stops():
    cfg = dataclasses.replace(OPEN, boss_beam_probs=(0.0, 1.0, 0.0), beam_follow_turn=(0.5, 0.5),
                              beam_follow_time=(20.0, 20.0), beam_follow_life=(60.0, 60.0))
    s = scene([_laser_boss(col=2)], player=(9, 4), pl_iframes=jnp.int32(10_000))
    while not np.asarray(s.lz_alive).any():
        s, _ = run(s, [(0, 0)], cfg=cfg)
    i = int(_beams(s)[0][0])
    a0 = float(s.lz_ang[i])
    s = s._replace(pl_pos=at(9, 7))                          # below: a larger angle
    s, _ = run(s, [(0, 0)] * 5, cfg=cfg)
    assert float(s.lz_ang[i]) - a0 == pytest.approx(5.0, abs=0.01)
    s, _ = run(s, [(0, 0)] * 10, cfg=cfg)
    a1 = float(s.lz_ang[i])
    assert 9.0 <= a1 - a0 <= 10.01                           # 20 updates of 0.5
    s, _ = run(s, [(0, 0)] * 5, cfg=cfg)
    assert float(s.lz_ang[i]) == a1 and bool(s.lz_alive[i])
    # And once on him it stays on him.
    s = s._replace(lz_left=s.lz_left.at[i].set(20.0), pl_pos=at(9, 5))
    s, _ = run(s, [(0, 0)] * 8, cfg=cfg)
    want = np.degrees(np.arctan2(1, 7))
    assert float(s.lz_ang[i]) == pytest.approx(want, abs=0.1)


def test_emitters_with_several_beams_spin_and_single_ones_do_not():
    cfg = dataclasses.replace(OPEN, beam_spin_prob=1.0, beam_spin_still=(2.0, 2.0),
                              beam_spin_life=(80.0, 80.0))
    for beams, spins in ((1, False), (2, True), (4, True)):
        s = scene([{**_emitter(4, 4), "beams": beams, "hp": 1e4}], player=(9, 4),
                  pl_iframes=jnp.int32(10_000))
        s, _ = run(s, [(0, 0)] * 20, cfg=cfg)
        i, ang = _beams(s)
        assert len(i) == beams
        assert (np.abs(_turned(np.round(ang / 90) * 90, ang)) > 1).all() == spins


def test_boss_laser_move_fires_and_hits_for_a_full_heart():
    s = scene([{"col": 7, "row": 1, "arch": C.ARCH_CHASER, "boss": 1, "speed": 0.0,
                "moves": 1 << C.BOSS_MOVES.index(C.MOVE_LASER), "mtimer": 1.0,
                "telegraph": 2.0, "hp": 500.0}], player=(7, 5))
    s, out = run(s, [(0, 0)] * 4)
    assert bool(np.asarray(s.lz_alive).any())
    assert int(np.asarray(s.lz_dmg)[np.argmax(np.asarray(s.lz_alive))]) == 2
    assert int(s.pl_hearts) == 4


def test_troll_bomb_explodes_after_its_fuse_near_the_player():
    cfg = dataclasses.replace(OPEN, bomb_drop_dist=(30.0, 30.0), bomb_fuse=(10.0, 10.0),
                        bomb_long_fuse_prob=0.0, bomb_big_prob=0.0)
    s = scene([{"col": 2, "row": 1, "arch": C.ARCH_SHOOTER, "timer": 1.0, "bomber": 1}],
              player=(7, 4))
    s, out = run(s, [(0, 0)] * 2, cfg=cfg)
    assert bool(np.asarray(s.bm_alive).any())
    assert sum(int(o[3]["hits"]) for o in out) == 0                # the fuse is burning
    s, out = run(s, [(0, 0)] * 6, cfg=cfg)
    assert sum(int(o[3]["hits"]) for o in out) == 1
    assert int(s.pl_hearts) == 5


def test_running_from_a_troll_bomb_avoids_it():
    cfg = dataclasses.replace(OPEN, bomb_drop_dist=(30.0, 30.0), bomb_fuse=(30.0, 30.0),
                        bomb_long_fuse_prob=0.0)
    s = scene([{"col": 2, "row": 1, "arch": C.ARCH_SHOOTER, "timer": 1.0, "bomber": 1}],
              player=(7, 4))
    s, _ = run(s, [(0, 0)] * 1, cfg=cfg)
    pos = np.asarray(s.bm_pos)[np.argmax(np.asarray(s.bm_alive))]
    away = W if pos[0] > float(s.pl_pos[0]) else E
    s, out = run(s, [(away, 0)] * 20, cfg=cfg)
    assert sum(int(o[3]["hits"]) for o in out) == 0


def test_exploding_fly_killed_next_to_the_player_hurts():
    # Killed by a tear at 5 tiles: harmless. Killed within the blast radius: a hit.
    far = scene([{"col": 12, "row": 4, "arch": C.ARCH_FLY, "speed": 0.0, "hp": 1.0,
                  "explode": 1}], player=(7, 4))
    far, out = run(far, [(0, S.SHOOT.index("E"))] * 16)
    assert not bool(np.asarray(far.en_alive)[0])
    assert sum(int(o[3]["hits"]) for o in out) == 0
    near = scene([{"col": 8.6, "row": 4, "arch": C.ARCH_FLY, "speed": 0.0, "hp": 1.0,
                   "radius": 4.0, "explode": 1}], player=(7, 4))
    near, out = run(near, [(0, S.SHOOT.index("E"))] * 6)
    assert not bool(np.asarray(near.en_alive)[0])
    assert sum(int(o[3]["hits"]) for o in out) == 1


def test_path_hint_points_around_a_rock_wall():
    # A rock wall between the player and the enemy with a gap at the top: the first
    # step heads for the gap (north-east), and the path is longer than the straight line.
    t = open_tiles()
    t[2:8, 9] = C.ROCK
    s = scene([{"col": 12, "row": 6, "arch": C.ARCH_SHOOTER}], player=(7, 6), tiles=t)
    s, out = run(s, [(0, 0)])
    dx, dy, dist, none = np.asarray(out[-1][0]["player"])[
        [S.PLAYER_FEATURES.index(k) for k in ("path_dx", "path_dy", "path_dist", "path_none")]]
    assert none == 0.0 and dy < 0 and dx >= 0
    assert dist * S.PATH_DIST_SCALE > 5.5


def test_path_hint_none_when_the_enemy_is_walled_off():
    t = open_tiles()
    t[1:-1, 9] = C.ROCK
    s = scene([{"col": 12, "row": 4, "arch": C.ARCH_SHOOTER}], player=(7, 4), tiles=t)
    s, out = run(s, [(0, 0)])
    p = np.asarray(out[-1][0]["player"])
    assert p[S.PLAYER_FEATURES.index("path_none")] == 1.0
    assert p[S.PLAYER_FEATURES.index("path_dist")] == 1.0


def test_progress_reward_for_walking_toward_a_far_enemy():
    cfg = dataclasses.replace(OPEN, reward_progress=0.01)
    s = scene([{"col": 13, "row": 4, "arch": C.ARCH_SHOOTER}], player=(2, 4))
    _, toward = run(s, [(E, 0)] * 20, cfg=cfg)
    _, away = run(s, [(W, 0)] * 20, cfg=cfg)
    assert sum(float(o[3]["progress"]) for o in toward) >= 2.0
    assert sum(float(o[3]["progress"]) for o in away) <= 0.0
    # Close in (within progress_near tiles) there is nothing more to gain.
    near = scene([{"col": 6, "row": 4, "arch": C.ARCH_SHOOTER}], player=(4, 4))
    _, out = run(near, [(E, 0)] * 4, cfg=cfg)
    assert sum(float(o[3]["progress"]) for o in out) == 0.0


def test_aimless_counts_shots_with_no_enemy_in_the_lane():
    cfg = dataclasses.replace(OPEN, reward_aimless=-0.005)
    s = scene([{"col": 12, "row": 4, "arch": C.ARCH_SHOOTER}], player=(7, 4))
    _, at_it = run(s, [(0, S.SHOOT.index("E"))] * 4, cfg=cfg)
    _, away = run(s, [(0, S.SHOOT.index("W"))] * 4, cfg=cfg)
    assert sum(float(o[3]["aimless"]) for o in at_it) == 0.0
    assert sum(float(o[3]["aimless"]) for o in away) >= 1.0
    assert sum(o[1] for o in away) < sum(o[1] for o in at_it)


def _standoff(enemy, n=30, actions=(0, 0), **over):
    cfg = dataclasses.replace(OPEN, standoff_after=10)
    s = scene([enemy], player=(2, 4))._replace(**over)
    s, out = run(s, [actions] * n, cfg=cfg)
    return s, sum(float(o[3]["standoff"]) for o in out), sum(o[1] for o in out)


def test_hurting_nothing_for_too_long_costs():
    still = dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0, hp=1000.0)
    s, n, reward = _standoff(still)
    assert int(s.dry) == 30 and n == 20
    assert reward == pytest.approx(30 * OPEN.reward_time + 20 * OPEN.reward_standoff, abs=1e-4)
    # Every hit starts the clock again.
    s = scene([still], player=(7, 4))
    s, out = _shoot_at_enemy(s, 40)
    assert int(s.dry) < 20


def test_the_standoff_clock_runs_only_when_something_could_be_hurt():
    host = dict(col=10, row=4, arch=C.ARCH_SHOOTER, guard=C.GUARD_NEAR, gtrigger=150.0,
                gopen=60.0, timer=30.0, telegraph=8.0)
    assert _standoff(host)[1] == 20                            # closed: walk up and it opens
    assert _standoff({**host, "gtimer": 1000.0})[1] == 0       # just closed: it can't open yet
    timed = dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0, guard=C.GUARD_TIMED,
                 open=0.0, gtimer=1000.0)
    assert _standoff(timed)[1] == 0                            # only its timer opens it
    assert _standoff({**timed, "open": 1.0})[1] == 20
    under = scene([dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0)]).en_under.at[0].set(True)
    s = scene([dict(col=10, row=4, arch=C.ARCH_CHASER, speed=0.0)])
    assert bool(engageable(s)) and not bool(engageable(s._replace(en_under=under)))


# --------------------------------------------------------------------------- v1.10

def test_worm_body_trails_the_head_on_its_ropes():
    # A head chasing the player from the right, two parts stacked on it at the start.
    s = scene([{"col": 12, "row": 4, "speed": 2.0},
               {"col": 12, "row": 4, "speed": 0.0, "parent": 0, "link": C.LINK_SEGMENT,
                "gap": 24.0, "ospeed": 2.0},
               {"col": 12, "row": 4, "speed": 0.0, "parent": 1, "link": C.LINK_SEGMENT,
                "gap": 24.0, "ospeed": 2.0}], player=(2, 4))
    s, _ = run(s, [(0, 0)] * 30)
    p = np.asarray(s.en_pos)
    assert p[0, 0] < p[1, 0] < p[2, 0]                      # strung out behind the head
    assert np.linalg.norm(p[1] - p[0]) == pytest.approx(24.0, abs=0.5)
    assert np.linalg.norm(p[2] - p[1]) == pytest.approx(24.0, abs=0.5)


def test_a_worm_part_whose_parent_dies_becomes_a_head():
    s = scene([{"col": 12, "row": 4, "speed": 2.0, "hp": 0.5},
               {"col": 13, "row": 4, "speed": 0.0, "parent": 0, "link": C.LINK_SEGMENT,
                "ospeed": 2.0}], player=(7, 4))
    s, _ = run(s, [(0, S.SHOOT.index("E"))] * 12)
    assert not bool(s.en_alive[0]) and bool(s.en_alive[1])
    assert int(s.en_parent[1]) == -1 and int(s.en_link[1]) == C.LINK_NONE
    assert float(s.en_speed[1]) == pytest.approx(2.0)


def test_orbiter_circles_its_host_blocks_tears_and_dies_with_it():
    s = scene([{"col": 10, "row": 4, "speed": 0.0, "arch": C.ARCH_SHOOTER, "hp": 100.0},
               {"col": 11, "row": 4, "arch": C.ARCH_FLY, "speed": 0.0, "parent": 0,
                "link": C.LINK_ORBIT, "gap": 40.0, "ospeed": 0.1,
                "guard": C.GUARD_NEVER}], player=(3, 4))
    s, _ = run(s, [(0, 0)] * 10)
    p = np.asarray(s.en_pos)
    assert np.linalg.norm(p[1] - p[0]) == pytest.approx(40.0, abs=0.1)
    assert float(s.en_orbit[1]) == pytest.approx(10 * 2 * 0.1, abs=1e-4)
    s = s._replace(en_hp=s.en_hp.at[0].set(-1.0), en_alive=s.en_alive.at[0].set(False))
    s, out = run(s, [(0, 0)])
    assert not bool(np.asarray(s.en_alive).any())
    assert bool(out[-1][3]["cleared"])


def test_burrowed_worm_is_intangible_and_its_body_too():
    s = scene([{"col": 8, "row": 4, "speed": 0.0, "burrow": 1, "btimer": 1.0},
               {"col": 8, "row": 4, "speed": 0.0, "parent": 0, "link": C.LINK_SEGMENT}],
              player=(7.6, 4))
    s, out = run(s, [(0, 0)] * 3)
    assert bool(s.en_under[0]) and bool(s.en_under[1])
    assert sum(int(o[3]["hits"]) for o in out) == 0          # overlapping, but underground
    obs = out[-1][0]
    ii = S.ENEMY_FEATURES.index("is_intangible")
    assert np.asarray(obs["enemies"])[:2, ii].tolist() == [1.0, 1.0]


def test_homing_shot_turns_toward_the_player_and_curving_shot_turns_steadily():
    s = scene([], player=(7, 6))
    up = jnp.array([0.0, -6.0])
    s = s._replace(pr_alive=s.pr_alive.at[:2].set(True),
                   pr_pos=s.pr_pos.at[0].set(at(7, 3)).at[1].set(at(3, 6)),
                   pr_vel=s.pr_vel.at[0].set(jnp.array([6.0, 0.0])).at[1].set(up),
                   pr_life=s.pr_life.at[:2].set(100), pr_radius=s.pr_radius.at[:2].set(7.0),
                   pr_homing=s.pr_homing.at[0].set(True), pr_curved=s.pr_curved.at[1].set(True),
                   pr_turn=s.pr_turn.at[0].set(5.0).at[1].set(2.0))
    s2, _ = run(s, [(0, 0)])
    v = np.asarray(s2.pr_vel)
    # Homing: heading east, the player is south: turned 2 x 5 degrees clockwise (down).
    assert np.degrees(np.arctan2(v[0, 1], v[0, 0])) == pytest.approx(10.0, abs=1e-3)
    assert np.degrees(np.arctan2(v[1, 1], v[1, 0])) == pytest.approx(-90.0 + 4.0, abs=1e-3)
    assert np.linalg.norm(v[0]) == pytest.approx(6.0, abs=1e-4)


def test_reset_makes_worms_and_orbiters_with_consistent_links():
    cfg = dataclasses.replace(C.SimConfig(), worm_prob=1.0, orbit_prob=1.0, n_enemies=(2, 4),
                              arch_probs=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0), boss_prob=0.0,
                              armed_prob=0.0)
    keys = jax.random.split(jax.random.PRNGKey(4), 16)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(keys)
    par, link, alive = np.asarray(s.en_parent), np.asarray(s.en_link), np.asarray(s.en_alive)
    assert (link == C.LINK_SEGMENT).sum() > 16 and (link == C.LINK_ORBIT).sum() > 0
    for e in range(16):
        for i in np.flatnonzero(link[e] > 0):
            assert alive[e, i] and 0 <= par[e, i] < C.E_MAX and alive[e, par[e, i]]
            assert par[e, i] != i
    guard = np.asarray(s.en_guard)
    assert (guard[link == C.LINK_ORBIT] == C.GUARD_NEVER).all()


# --------------------------------------------------------------------------- v1.11

def test_stomp_shadow_tracks_then_lands_and_hurts_only_when_landed():
    stomp = 1 << C.BOSS_MOVES.index(C.MOVE_STOMP)
    cfg = dataclasses.replace(OPEN, stomp_shadow=(30.0, 30.0), stomp_land=(10.0, 10.0),
                              stomp_lock=12.0, stomp_speed=4.5)
    s = scene([{"col": 6.5, "row": 4, "arch": C.ARCH_CHASER, "boss": 1, "speed": 0.0,
                "moves": stomp, "mtimer": 1.0, "telegraph": 2.0, "hp": 500.0,
                "radius": 30.0}], player=(5, 4))
    s, out = run(s, [(0, 0)] * 3, cfg=cfg)                 # windup, then the shadow
    assert int(s.en_move[0]) == C.MOVE_STOMP and bool(s.en_under[0])
    ef = {k: i for i, k in enumerate(S.ENEMY_FEATURES)}
    row = np.asarray(out[-1][0]["enemies"])[0]
    assert row[ef["is_intangible"]] == 1 and row[ef["attacking"]] == 1
    assert row[ef["jumping"]] == 0 and row[ef["height"]] == 0
    s, out = run(s, [(0, 0)] * 6, cfg=cfg)                 # it reaches the player: no hit
    assert sum(int(o[3]["hits"]) for o in out) == 0
    assert float(jnp.linalg.norm(s.en_pos[0] - s.pl_pos)) < 10.0
    s, out = run(s, [(0, 0)] * 8, cfg=cfg)                 # lands on a player who stayed
    assert not bool(s.en_under[0])
    assert sum(int(o[3]["hits"]) for o in out) == 1


def test_stomp_can_be_dodged_during_the_lock():
    stomp = 1 << C.BOSS_MOVES.index(C.MOVE_STOMP)
    cfg = dataclasses.replace(OPEN, stomp_shadow=(30.0, 30.0), stomp_land=(10.0, 10.0),
                              stomp_lock=12.0, stomp_speed=4.5)
    s = scene([{"col": 7, "row": 4, "arch": C.ARCH_CHASER, "boss": 1, "speed": 0.0,
                "moves": stomp, "mtimer": 1.0, "telegraph": 2.0, "hp": 500.0,
                "radius": 25.0}], player=(7, 4))
    # Stand under it while it tracks, run east once it locks (9 steps in: 18 updates).
    s, _ = run(s, [(0, 0)] * 10, cfg=cfg)
    s, out = run(s, [(E, 0)] * 10, cfg=cfg)
    assert sum(int(o[3]["hits"]) for o in out) == 0



# --------------------------------------------------------------------------- v1.12

def test_aimed_dasher_dashes_at_the_player_off_axis_and_stops():
    cfg = dataclasses.replace(OPEN, dash_time=(10.0, 10.0), dash_aim_error=0.0)
    # Player two tiles right and two down: no axis line-up, an axis charger wouldn't go.
    s = scene([{"col": 3, "row": 2, "arch": C.ARCH_CHARGER, "speed": 0.0, "timer": 0.0,
                "aimed": 1, "charge_speed": 10.0, "align": 5.0, "period": 200.0}],
              player=(5, 4))
    s, _ = run(s, [(0, 0)], cfg=cfg)
    v = np.asarray(s.en_vel[0])
    assert np.linalg.norm(v) == pytest.approx(10.0, rel=1e-3)
    assert v[0] > 6 and v[1] > 6                          # diagonal, toward the player
    s, _ = run(s, [(0, 0)] * 6, cfg=cfg)                  # 10 updates, then it rests
    assert float(s.en_dash[0]) == 0.0
    assert float(jnp.linalg.norm(s.en_vel[0])) < 1.0
    s0 = scene([{"col": 3, "row": 2, "arch": C.ARCH_CHARGER, "speed": 0.0, "timer": 0.0,
                 "charge_speed": 10.0, "align": 5.0}], player=(5, 4))
    s0, _ = run(s0, [(0, 0)], cfg=cfg)
    assert float(s0.en_dash[0]) == 0.0                    # the axis charger waits


def test_ambusher_hides_approaches_surfaces_near_and_dashes():
    cfg = dataclasses.replace(OPEN, ambush_windup=(4.0, 4.0), ambush_up=(60.0, 60.0),
                              dash_time=(30.0, 30.0), dash_aim_error=0.0)
    s = scene([{"col": 1, "row": 4, "arch": C.ARCH_CHARGER, "speed": 3.0, "aimed": 1,
                "ambush": 1, "under": 1, "btimer": 0.0, "gap": 60.0, "timer": 0.0,
                "charge_speed": 8.0, "period": 200.0}], player=(6, 4))
    ef = {k: i for i, k in enumerate(S.ENEMY_FEATURES)}
    s, out = run(s, [(0, 0)] * 5, cfg=cfg)
    assert bool(s.en_under[0]) and float(s.en_pos[0, 0]) > 1 * C.TILE + 20  # moving, hidden
    assert np.asarray(out[-1][0]["enemies"])[0][ef["is_intangible"]] == 1
    assert sum(int(o[3]["hits"]) for o in out) == 0
    for _ in range(30):
        s, _ = run(s, [(0, 0)], cfg=cfg)
        if not bool(s.en_under[0]):
            break
    assert not bool(s.en_under[0])
    d = float(jnp.linalg.norm(s.en_pos[0] - s.pl_pos))
    assert 40.0 < d <= 62.0                                # surfaced near the player
    s, out = run(s, [(0, 0)] * 6, cfg=cfg)                 # windup, then a dash into it
    assert sum(int(o[3]["hits"]) for o in out) >= 1


def test_ambusher_dives_again_after_its_time_up():
    cfg = dataclasses.replace(OPEN, ambush_hidden=(20.0, 20.0), ambush_emerge=(50.0, 50.0))
    s = scene([{"col": 2, "row": 4, "arch": C.ARCH_CHARGER, "speed": 2.0, "aimed": 1,
                "ambush": 1, "btimer": 6.0, "timer": 500.0}], player=(12, 4))
    s, _ = run(s, [(0, 0)] * 4, cfg=cfg)
    assert bool(s.en_under[0])
    assert float(s.en_gap[0]) == pytest.approx(50.0)


def test_default_rooms_have_aimed_dashers_and_ambushers():
    keys = jax.random.split(jax.random.PRNGKey(3), 64)
    s, _ = jax.vmap(lambda k: reset(k, C.SimConfig()))(keys)
    alive = np.asarray(s.en_alive)
    amb = np.asarray(s.en_ambush) & alive
    aimed = np.asarray(s.en_aimed) & alive
    charger = (np.asarray(s.en_arch) == C.ARCH_CHARGER) & alive
    assert amb.sum() > 5 and (aimed & ~amb).sum() > 5 and (charger & ~aimed).sum() > 5
    assert (np.asarray(s.en_under)[amb]).all() and not np.asarray(s.en_boss)[amb].any()
    assert (aimed <= charger).all()


# --------------------------------------------------------------------------- v1.13

def test_procedural_volleys_vary_shape_count_and_speed():
    from sim.env import _spawn_projectiles
    s = scene([{"col": 3 + (i % 8), "row": 1 + 2 * (i // 8), "arch": C.ARCH_SHOOTER,
                "proc": 1, "proj_speed": 8.0, "radius": 20.0} for i in range(8)],
              player=(7, 7))
    s = s._replace(pr_alive=jnp.zeros(C.P_MAX, bool))
    aim = s.pl_pos[None, :] - s.en_pos
    fire = jnp.arange(C.E_MAX) < 1
    counts, spans, speed_sd = [], [], []
    for k in range(40):
        out = _spawn_projectiles(s, fire, aim, jax.random.PRNGKey(k), OPEN)
        alive = np.asarray(out.pr_alive)
        v = np.asarray(out.pr_vel)[alive]
        counts.append(alive.sum())
        ang = np.sort(np.arctan2(v[:, 1], v[:, 0]))
        gaps = np.diff(np.concatenate([ang, ang[:1] + 2 * np.pi]))
        spans.append(2 * np.pi - gaps.max())                  # arc the volley covers
        speed_sd.append(np.linalg.norm(v, axis=1).std())
        start = np.asarray(out.pr_pos)[alive]
        assert (np.abs(start - np.asarray(s.en_pos[0])) <= 20.0 * 0.6 + 1e-3).all()
    counts = np.array(counts)
    assert counts.min() >= 3 and counts.max() <= 12 and len(set(counts.tolist())) >= 5
    assert min(spans) < 0.2 and max(spans) > 5.0               # a stream ... a ring
    assert max(speed_sd) > 1.0 and min(speed_sd) < max(speed_sd) / 2
    # Without the flag the volley is the fixed pattern: one aimed shot at its speed.
    out = _spawn_projectiles(s._replace(en_proc=jnp.zeros(C.E_MAX, bool)), fire, aim,
                             jax.random.PRNGKey(0), OPEN)
    v = np.asarray(out.pr_vel)[np.asarray(out.pr_alive)]
    assert len(v) == 1 and np.linalg.norm(v[0]) == pytest.approx(8.0, rel=1e-4)


EDGE = 0.5 + 26.0 / C.TILE               # tiles: a boss of size 26 touching a wall


def _patroller(side, **over):
    return {"col": 7, "row": 4, "arch": C.ARCH_FLY, "boss": 1, "hp": 1e4, "radius": 26.0,
            "speed": 10.0, "patrol": side, **over}


@pytest.mark.parametrize("side,across,wall", [
    (C.CLING_TOP, 1, 0.0), (C.CLING_BOTTOM, 1, 8.0), (C.CLING_LEFT, 0, 0.0),
    (C.CLING_RIGHT, 0, 14.0)])
def test_a_patrolling_boss_flies_from_corner_to_corner_along_its_wall(side, across, wall):
    player = (7, 6) if side != C.CLING_BOTTOM else (7, 2)
    s = scene([_patroller(side)], player=player, pl_iframes=jnp.int32(10_000))
    s, _ = run(s, [(0, 0)] * 15)                             # there within 30 updates
    at_, ways = [], []
    for t in range(90):
        s, _ = run(s, [(0, 0)], key=t)
        at_.append(np.asarray(s.en_pos[0]))
        ways.append(float(s.en_vel[0, 1 - across]))
    at_ = np.array(at_) / C.TILE
    np.testing.assert_allclose(np.abs(at_[:, across] - wall), EDGE, atol=0.01)
    last = (14 if across else 8) - EDGE
    along = at_[:, 1 - across]
    assert along.min() == pytest.approx(EDGE, abs=0.3) and along.max() == pytest.approx(
        last, abs=0.3)
    ways = np.array(ways)
    assert set(np.round(ways)) <= {-10.0, 0.0, 10.0} and (ways == 0).mean() < 0.15
    flips = (np.diff(np.sign(ways[ways != 0])) != 0).sum()
    assert flips >= 3


def test_a_patrolling_boss_runs_over_who_stands_by_its_wall_and_nobody_else():
    for row, hit in ((1, True), (4, False)):
        s = scene([_patroller(C.CLING_TOP, col=2, row=1)], player=(9, row))
        _, out = run(s, [(0, 0)] * 40)
        assert bool(_hits(out)) == hit


def test_a_patrolling_boss_shoots_on_the_way_and_comes_back_after_a_slam():
    s = scene([_patroller(C.CLING_TOP, armed=1, gun_t=20.0, gun_period=20.0)], player=(7, 7),
              pl_iframes=jnp.int32(10_000))
    s, _ = run(s, [(0, 0)] * 14)
    assert np.asarray(s.pr_alive).any() and float(np.abs(s.en_vel[0, 0])) == 10.0
    slam = _patroller(C.CLING_TOP, moves=1, mtimer=30.0, telegraph=4.0, hop_dur=12.0,
                      hop_range=400.0, ghost=1)
    s = scene([slam], player=(7, 6), pl_iframes=jnp.int32(10_000))
    cfg = dataclasses.replace(OPEN, boss_base_time=(1e3, 1e3))
    ys = []
    for t in range(50):
        s, _ = run(s, [(0, 0)], key=t, cfg=cfg)
        ys.append(float(s.en_pos[0, 1]) / C.TILE)
    assert ys[12] == pytest.approx(EDGE, abs=0.01) and max(ys) > 4
    assert ys[-1] == pytest.approx(EDGE, abs=0.01)


def test_some_bosses_patrol_and_nobody_else():
    cfg = C.SimConfig(boss_prob=0.3)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(5), 512))
    boss = np.asarray(s.en_alive & s.en_boss)
    pat = np.asarray(s.en_patrol) >= 0
    assert 0.12 < pat[boss].mean() < 0.28
    assert not (pat & ~np.asarray(s.en_boss)).any()
    assert np.asarray(s.en_flying)[pat & boss].all()
    assert set(np.asarray(s.en_arch)[pat & boss]) <= {C.ARCH_FLY, C.ARCH_SHOOTER}
    assert set(np.asarray(s.en_patrol)[pat & boss]) == {0, 1, 2, 3}


def test_default_rooms_have_procedural_shooters_mostly_bosses():
    keys = jax.random.split(jax.random.PRNGKey(4), 128)
    s, _ = jax.vmap(lambda k: reset(k, C.SimConfig()))(keys)
    alive = np.asarray(s.en_alive)
    proc = np.asarray(s.en_proc) & alive
    shoots = (np.asarray(s.en_armed) | (np.asarray(s.en_arch) == C.ARCH_SHOOTER)) & alive
    boss = np.asarray(s.en_boss) & alive
    assert (proc <= shoots).all()
    assert proc[boss & shoots].mean() > 0.5 and proc[~boss & shoots].mean() < 0.3


# --------------------------------------------------------------------------- v1.14

def _emitter(col, row, **over):
    return {"col": col, "row": row, "arch": C.ARCH_SHOOTER, "trig": 1, "timer": 0.0,
            "period": 40.0, "wdur": 20.0, "align": 20.0, "beams": 1, "speed": 0.0, **over}


def test_triggered_emitter_waits_until_the_player_lines_up():
    s, _ = run(scene([_emitter(3, 2)], player=(8, 6)), [(0, 0)] * 30)
    assert not np.asarray(s.lz_alive).any() and float(s.en_wind[0]) == 0
    s, _ = run(scene([_emitter(3, 4)], player=(8, 4)), [(0, 0)] * 2)
    assert float(s.en_wind[0]) > 0


def test_triggered_beam_keeps_the_axis_fixed_when_the_charge_began():
    s = scene([_emitter(3, 4)], player=(8, 4))
    s, out = run(s, [(0, 0)] * 2)
    att = S.ENEMY_FEATURES.index("attacking")
    assert float(out[-1][0]["enemies"][0][att]) == 1           # the charge is visible
    s = s._replace(pl_pos=at(3, 7))                            # now lined up below instead
    for _ in range(12):
        s, _ = run(s, [(0, 0)])
        if np.asarray(s.lz_alive).any():
            break
    lz = np.asarray(s.lz_alive)
    assert lz.sum() == 1 and float(np.asarray(s.lz_ang)[lz][0]) == pytest.approx(0.0, abs=1e-3)
    assert np.allclose(np.asarray(s.en_vel[0]), 0.0)


@pytest.mark.parametrize("beams", [2, 4])
def test_triggered_emitter_fires_several_beams(beams):
    s = scene([_emitter(3, 4, beams=beams)], player=(8, 4))
    seen = set()
    for _ in range(14):
        s, _ = run(s, [(0, 0)])
        lz = np.asarray(s.lz_alive)
        seen |= {int(round(float(a))) % 360 for a in np.asarray(s.lz_ang)[lz]}
    assert seen == ({0, 180} if beams == 2 else {0, 90, 180, 270})


def test_wall_clinger_tracks_over_pits_and_fires_inward():
    tiles = np.array(scene().tiles)
    tiles[1:3, 1:14] = C.PIT
    y = C.CLING_OFFSET / C.TILE
    s = scene([_emitter(3, y, cling=C.CLING_TOP, beams=0, speed=4.0, wdur=10.0)],
              player=(11, 6), tiles=tiles)
    x0 = float(s.en_pos[0, 0])
    shots = []
    for _ in range(60):
        s, _ = run(s, [(0, 0)])
        assert float(s.en_pos[0, 1]) == pytest.approx(C.CLING_OFFSET, abs=1e-3)
        live = np.asarray(s.pr_alive)
        shots += np.asarray(s.pr_vel)[live].tolist()
    assert float(s.en_pos[0, 0]) - x0 > 4 * C.TILE
    assert shots and all(v[1] > 0 and abs(v[0]) < 1e-2 for v in shots)
    assert float(s.pl_path[-1]) == 1                           # path_none: over the pits


@pytest.mark.parametrize("side", range(4))
def test_wall_clingers_stay_on_their_wall(side):
    cfg = dataclasses.replace(C.SimConfig(), cling_prob=1.0, corridor_prob=0.0)
    keys = jax.random.split(jax.random.PRNGKey(side), 32)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(keys)
    on = np.asarray((s.en_cling == side) & s.en_alive)
    assert on.sum() > 3
    ax = 1 if side <= C.CLING_BOTTOM else 0
    v = jax.jit(jax.vmap(step, in_axes=(0, 0, 0, None)), static_argnums=3)
    s2 = s
    for i in range(25):
        s2, *_ = v(s2, jnp.zeros((32, 2), jnp.int32),
                   jax.random.split(jax.random.PRNGKey(i), 32), cfg)
    same = on & np.asarray(s2.en_cling == side) & np.asarray(s2.en_alive)
    a, b = np.asarray(s.en_pos)[same][:, ax], np.asarray(s2.en_pos)[same][:, ax]
    np.testing.assert_allclose(a, b, atol=0.1)


def test_lakes_leave_a_playable_room():
    cfg = dataclasses.replace(C.SimConfig(), lake_prob=1.0, corridor_prob=0.0)
    keys = jax.random.split(jax.random.PRNGKey(5), 256)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(keys)
    tiles = np.asarray(s.tiles)
    pits = (tiles == C.PIT).sum((1, 2))
    assert (pits >= 7).mean() > 0.6                           # L rooms get none
    c = np.round(np.asarray(s.pl_pos) / C.TILE).astype(int)
    assert (tiles[np.arange(256), c[:, 1], c[:, 0]] == C.FLOOR).all()
    assert np.asarray(s.en_alive).any(1).all()
    # Some shooters stand across the lake, where no walk from the player's tile leads.
    from sim import room as R
    shooters = np.asarray(s.en_alive & (s.en_arch == C.ARCH_SHOOTER) & ~s.en_boss)
    cut_off = 0
    for i in np.flatnonzero(shooters.any(1)):
        start = jnp.zeros(tiles[i].shape, bool).at[c[i, 1], c[i, 0]].set(True)
        reach = np.asarray(R.flood(start, jnp.asarray(tiles[i] == C.FLOOR)))
        e = np.round(np.asarray(s.en_pos[i]) / C.TILE).astype(int)[shooters[i]]
        cut_off += int((~reach[e[:, 1], e[:, 0]]).sum())
    assert cut_off > 10


def test_default_rooms_have_the_v114_mechanics():
    keys = jax.random.split(jax.random.PRNGKey(6), 512)
    s, _ = jax.vmap(lambda k: reset(k, C.SimConfig()))(keys)
    alive = np.asarray(s.en_alive)
    cling = (np.asarray(s.en_cling) >= 0) & alive
    trig = np.asarray(s.en_trig) & alive
    walker = np.isin(np.asarray(s.en_arch), (C.ARCH_CHASER, C.ARCH_HOPPER, C.ARCH_CHARGER))
    assert 0.03 < cling.any(1).mean() < 0.2 and (trig & ~cling).sum() > 30
    assert (np.asarray(s.en_explode) & walker & alive).sum() > 20
    other = (np.asarray(s.en_armed) | np.asarray(s.en_laser) | np.asarray(s.en_bomber)
             | np.asarray(s.en_proc) | np.asarray(s.en_boss))
    assert not (trig & other).any()


@pytest.mark.parametrize("side", range(4))
def test_wall_clingers_can_be_shot_from_across_a_strip_of_pits(side):
    tiles = np.array(scene().tiles)
    o = C.CLING_OFFSET / C.TILE
    col, row, player, face = {
        C.CLING_TOP: (7, o, (7, 5), "N"), C.CLING_BOTTOM: (7, 8 - o, (7, 3), "S"),
        C.CLING_LEFT: (o, 4, (5, 4), "W"), C.CLING_RIGHT: (14 - o, 4, (9, 4), "E")}[side]
    band = {C.CLING_TOP: np.s_[1:5, 1:14], C.CLING_BOTTOM: np.s_[4:8, 1:14],
            C.CLING_LEFT: np.s_[1:8, 1:5], C.CLING_RIGHT: np.s_[1:8, 10:14]}[side]
    tiles[band] = C.PIT
    s = scene([_emitter(col, row, cling=side, beams=0, timer=1e6, hp=7.0)],
              player=player, tiles=tiles)
    s, out = run(s, [(0, S.SHOOT.index(face))] * 60)
    assert any(bool(o[3]["cleared"]) for o in out)


# ------------------------------------------------------------------ v1.15

def test_retracting_spikes_hurt_only_while_they_are_up():
    tiles = np.array(scene().tiles)
    tiles[4, 7] = C.SPIKES_CYCLE
    # An unkillable far-off enemy would end the room: a live one keeps it going.
    s = scene([{"col": 1, "row": 1, "speed": 0.0, "arch": C.ARCH_SHOOTER}], tiles=tiles)
    s = s._replace(frame0=s.frame, spike_phase=jnp.zeros_like(s.spike_phase))
    up_at, hit_at = [], []
    for _ in range(2 * S.SPIKE_PERIOD // S.DECISION_INTERVAL):
        ups = [bool(np.asarray(C.spikes_up(s.frame + i, s.frame0, s.spike_phase))[4, 7])
               for i in range(S.DECISION_INTERVAL)]
        s = s._replace(pl_iframes=jnp.int32(0), pl_hearts=jnp.int32(6), pl_pos=at(7, 4))
        s, out = run(s, [(0, 0)])
        up_at.append(any(ups))
        hit_at.append(int(out[0][3]["hits"]) > 0)
    assert hit_at == up_at
    assert 0 < sum(up_at) < len(up_at)


def test_explosive_tears_hurt_him_up_close_only():
    near = [{"col": 8.5, "row": 4, "hp": 1000.0, "speed": 0.0, "arch": C.ARCH_SHOOTER}]
    far = [{**near[0], "col": 13}]
    east = [(0, S.SHOOT.index("E"))] * 25

    def hits(enemies, explosive):
        s = scene(enemies, pl_explosive=jnp.asarray(explosive), pl_hearts=jnp.int32(12),
                  pl_max_hearts=jnp.int32(12))
        _, out = run(s, east)
        return sum(int(o[3]["hits"]) for o in out)

    assert hits(near, True) > 0
    assert hits(near, False) == 0
    assert hits(far, True) == 0


def test_the_next_room_of_a_sequence_keeps_the_player():
    cfg = dataclasses.replace(C.SimConfig(), seq_rooms=(4, 4), seq_heal_prob=0.0)
    prev, _ = reset(jax.random.PRNGKey(1), cfg)
    assert int(prev.rooms_left) == 4
    prev = prev._replace(pl_hearts=jnp.int32(2), pl_damage=jnp.float32(9.25),
                         pl_active_max=jnp.int32(6), pl_active_charge=jnp.int32(3))
    key = jax.random.PRNGKey(2)
    fresh, _ = reset(key, cfg)
    s, obs = reset(key, cfg, prev, True)
    assert (int(s.pl_hearts), float(s.pl_damage), int(s.pl_active_charge),
            int(s.rooms_left)) == (2, 9.25, 4, 3)
    assert np.allclose(s.en_pos, fresh.en_pos) and (np.asarray(s.tiles) == fresh.tiles).all()
    hearts = S.PLAYER_FEATURES.index("red")
    alone, _ = reset(key, cfg, prev, False)
    assert int(alone.pl_hearts) == int(fresh.pl_hearts) and int(alone.rooms_left) == 4
    assert float(obs["player"][hearts]) == pytest.approx(2 / S.HEART_SCALE)


def test_health_found_between_rooms_never_exceeds_the_containers():
    cfg = dataclasses.replace(C.SimConfig(), seq_rooms=(4, 4), seq_heal_prob=1.0)
    prev, _ = reset(jax.random.PRNGKey(1), cfg)
    keys = jax.random.split(jax.random.PRNGKey(3), 64)

    def after(h):
        p = prev._replace(pl_hearts=jnp.int32(h), pl_max_hearts=jnp.int32(6))
        return np.asarray(jax.vmap(lambda k: reset(k, cfg, p, True)[0].pl_hearts)(keys))

    got = after(1)
    lo, hi = cfg.seq_heal
    assert set(got) <= set(range(1 + lo, 2 + hi)) and len(set(got)) > 1
    assert (after(6) == 6).all()


# ------------------------------------------------------------------ v1.16

@pytest.mark.parametrize("radius", [14.0, 21.0, 26.0, 36.0])
@pytest.mark.parametrize("corner", [(0.84, 6.93), (13.12, 0.91), (0.84, 0.95), (13.0, 7.0)])
def test_a_body_overlapping_a_corner_is_never_pushed_into_the_wall(radius, corner):
    from sim import room as R
    solid = R.solid_masks(reset(jax.random.PRNGKey(0), OPEN)[0].tiles)[0]
    goals = jnp.stack([at(7, 4), at(1, 1), at(13, 1), at(1, 7), at(13, 7)])

    def walk(goal):
        def body(pos, _):
            d = goal - pos
            step_ = d * jnp.minimum(1.0, 4.0 / jnp.maximum(jnp.linalg.norm(d), 1e-3))
            pos, _ = R.move_box(pos, step_, radius, solid)
            return pos, R.solid_at(solid, *R.tile_of(pos))
        return jax.lax.scan(body, at(*corner), None, length=200)

    end, inside = jax.vmap(walk)(goals)
    assert not np.asarray(inside).any()
    assert float(jnp.linalg.norm(end[0] - goals[0])) < 5.0     # it gets out of the corner


def test_stranded_shooters_can_be_shot_from_where_the_player_can_walk():
    from sim import room as R
    cfg = dataclasses.replace(OPEN, lake_prob=1.0, stranded_prob=1.0, n_enemies=(4, 4),
                              arch_probs=(0.0, 0.0, 1.0, 0.0, 0.0, 0.0),
                              rock_density=(0.0, 0.12), guard_probs=(0.5, 0.0, 0.5, 0.0))
    s, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(3), 200))
    seen = 0
    for i in range(200):
        walk, _, shot = R.solid_masks(s.tiles[i])
        c, r = R.tile_of(s.pl_pos[i])
        reach = R.flood(jnp.zeros_like(walk).at[r, c].set(True), ~walk)
        ok = np.asarray(R.firing_spots(reach, shot, 3))
        ec, er = (np.asarray(v) for v in R.tile_of(s.en_pos[i]))
        for e in np.nonzero(np.asarray(s.en_alive[i]))[0]:
            if not reach[er[e], ec[e]]:
                seen += 1
                assert ok[er[e], ec[e]] and s.en_guard[i, e] != C.GUARD_NEAR
    assert seen > 20


# --------------------------------------------------------------------------- on since v1.18

HOLD = dataclasses.replace(OPEN, guard_tear_hold=12.0)
LOBS = dataclasses.replace(OPEN, lob_prob=1.0, boss_lob_prob=1.0)


def test_default_rooms_have_the_v118_mechanics_and_they_can_be_switched_off():
    d = C.SimConfig()
    assert d.guard_tear_hold > 0
    keys = jax.random.split(jax.random.PRNGKey(2), 256)
    s, _ = jax.vmap(lambda k: reset(k, d))(keys)
    assert int((s.en_lob & s.en_alive & s.en_boss).sum()) and int(
        (s.en_lob & s.en_alive & ~s.en_boss).sum())
    off = dataclasses.replace(d, lob_prob=0.0, boss_lob_prob=0.0)
    s, _ = jax.vmap(lambda k: reset(k, off))(keys)
    assert not bool(s.en_lob.any())


def test_tears_keep_a_closed_host_shut():
    """T17: under fire a Host in reach stays closed; left alone it opens soon after."""
    host = dict(col=10, row=4, arch=C.ARCH_SHOOTER, guard=C.GUARD_NEAR, gtrigger=150.0,
                gopen=60.0, gtimer=16.0, timer=1000.0, hp=1000.0)
    wait, fire = [(0, 0)], [(0, S.SHOOT.index("E"))]
    fast = {"pl_fire_delay": jnp.float32(4.0)}

    def opened(actions, cfg):
        s, first = scene([host], player=(7, 4), **fast), None
        for i, a in enumerate(actions):
            s, _ = run(s, [a], key=i, cfg=cfg)
            if first is None and bool(s.en_open[0]):
                first = i + 1
        return first

    assert opened(wait * 40, HOLD) == opened(wait * 40, OPEN) == 8
    assert opened(fire * 40, OPEN) == 8                       # as before: distance alone decides
    assert opened(fire * 40, HOLD) is None
    late = opened(fire * 40 + wait * 20, HOLD)
    assert 40 < late <= 40 + 12                               # tears in flight, then 12 updates


def test_an_open_host_and_timed_guards_ignore_the_hold():
    for enemy in (dict(guard=C.GUARD_NEAR, open=1.0, gtimer=20.0, gopen=60.0, gtrigger=1.0),
                  dict(guard=C.GUARD_TIMED, open=0.0, gtimer=20.0, gopen=1000.0)):
        e = dict(col=9, row=4, arch=C.ARCH_SHOOTER, timer=1000.0, hp=1000.0, **enemy)
        a, _ = run(scene([e]), [(0, S.SHOOT.index("E"))] * 15, cfg=OPEN)
        b, _ = run(scene([e]), [(0, S.SHOOT.index("E"))] * 15, cfg=HOLD)
        assert bool(a.en_open[0]) == bool(b.en_open[0]) == (enemy["guard"] == C.GUARD_TIMED)


def test_shooting_a_closed_host_doesnt_stop_the_standoff_clock():
    host = dict(col=10, row=4, arch=C.ARCH_SHOOTER, guard=C.GUARD_NEAR, gtrigger=150.0,
                gtimer=16.0, timer=1000.0, hp=1000.0)
    s, _ = run(scene([host], pl_fire_delay=jnp.float32(4.0)), [(0, S.SHOOT.index("E"))] * 60,
               cfg=HOLD)
    assert not bool(s.en_open[0]) and int(s.dry) >= 57         # it counts from 12 updates on


def _lob(player=(7, 4), life=30, cfg=LOBS, **over):
    """A lobbed shot 4 tiles west of the room's middle, flying east at 4 units per update."""
    s = scene([dict(col=12, row=1, arch=C.ARCH_CHASER, speed=0.0)], player=player,
              pl_hearts=jnp.int32(6))
    s = s._replace(pr_alive=s.pr_alive.at[0].set(True), pr_boom=s.pr_boom.at[0].set(True),
                   pr_pos=s.pr_pos.at[0].set(at(4, 4)), pr_life=s.pr_life.at[0].set(life),
                   pr_vel=s.pr_vel.at[0].set(jnp.array([4.0, 0.0])),
                   pr_radius=s.pr_radius.at[0].set(C.PROJ_RADIUS), **over)
    s, out = run(s, [(0, 0)] * 20, cfg=cfg)
    return s, [int(o[3]["hits"]) for o in out]


def test_a_lobbed_shot_passes_overhead_and_explodes_where_it_lands():
    """T15: it lands 120 units on, at tile 7; 75 units around that it costs half a heart."""
    s, hits = _lob(player=(7, 4))
    assert sum(hits) == 1 and hits[14] == 1 and int(s.pl_hearts) == 5      # update 30
    assert sum(_lob(player=(5.5, 4))[1]) == 1                 # overhead first, then in the blast
    assert sum(_lob(player=(5, 4))[1]) == 0                   # flew over him, landed 80 away
    assert sum(_lob(player=(7, 6))[1]) == 0
    assert not bool(s.pr_alive.any())


def test_a_lobbed_shot_goes_off_at_a_wall():
    tiles = np.asarray(scene().tiles).copy()
    tiles[4, 6] = C.ROCK
    _, hits = _lob(player=(7, 4), tiles=jnp.asarray(tiles))
    assert sum(hits) == 1 and hits.index(1) < 12


def test_lobbers_throw_single_shots_that_come_down():
    s = scene([dict(col=3, row=4, arch=C.ARCH_SHOOTER, timer=3.0, period=1000.0, proj_speed=4.0)],
              player=(11, 4))
    s = s._replace(en_lob=s.en_lob.at[0].set(True))
    heights, seen = [], 0
    for i in range(30):
        s, _ = run(s, [(0, 0)], key=i, cfg=LOBS)
        if bool(s.pr_alive.any()):
            seen += 1
            assert int(s.pr_alive.sum()) == 1 and bool(s.pr_boom[s.pr_alive][0])
            heights.append(float(s.pr_height[s.pr_alive][0]))
    lo, hi = LOBS.lob_time
    assert lo / 2 - 2 <= seen <= hi / 2 + 1
    assert min(heights) < 1.5 * C.LOB_HEIGHT and heights[-1] > -25.0


def test_lobbers_are_drawn_from_those_that_shoot():
    cfg = C.SimConfig(lob_prob=0.5, boss_lob_prob=0.0, n_enemies=(5, 9))
    s, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(4), 128))
    lob = np.asarray(s.en_lob & s.en_alive)
    can = np.asarray(((s.en_arch == C.ARCH_SHOOTER) | s.en_armed) & s.en_alive & ~s.en_boss)
    assert lob.sum() > 50 and not (lob & ~can).any()
    assert (np.asarray(s.en_n_shots)[lob] == 1).all()
    speed = np.asarray(s.en_proj_speed)[lob]
    assert speed.min() >= cfg.lob_speed[0] and speed.max() <= cfg.lob_speed[1]


# --------------------------------------------------------------------------- v1.19

def _many(n=256, seed=0, **over):
    cfg = C.SimConfig(**over)
    s, _ = jax.vmap(lambda k: reset(k, cfg))(jax.random.split(jax.random.PRNGKey(seed), n))
    return s, cfg


def test_a_boss_room_holds_one_or_two_bosses_and_few_others():
    s, cfg = _many(512, boss_prob=0.3, worm_prob=0.0, orbit_prob=0.0)
    alive = np.asarray(s.en_alive)
    boss = np.asarray(s.en_boss) & alive
    rooms = boss.any(1)
    nb, rest = boss.sum(1)[rooms], (alive & ~boss).sum(1)[rooms]
    assert set(nb) == {1, 2} and (nb == 1).mean() > 0.75
    assert rest.max() <= len(cfg.boss_companion_probs) - 1 and (nb + rest).max() <= 7
    assert abs((rest == 0).mean() - cfg.boss_companion_probs[0]) < 0.08
    assert not (boss & (np.asarray(s.en_guard) == C.GUARD_NEVER)).any()
    old, _ = _many(512, boss_prob=0.3, worm_prob=0.0, orbit_prob=0.0,
                   boss_count_probs=(), boss_companion_probs=())
    was = np.asarray(old.en_alive)
    b = np.asarray(old.en_boss) & was
    assert (b.any(1) == rooms).all()                       # the same rooms are boss rooms,
    assert (was[~rooms] == alive[~rooms]).all()            # and the others are untouched
    assert b.sum(1).max() > 2 and np.asarray(old.en_alive).sum(1)[b.any(1)].mean() > 4.0


def test_bosses_have_a_shot_speed_range_of_their_own():
    over = dict(proj_speed=(5.0, 6.0), boss_proj_speed=(11.0, 12.0), boss_prob=0.3,
                lob_prob=0.0, boss_lob_prob=0.0, worm_prob=0.0, orbit_prob=0.0)
    s, _ = _many(**over)
    alive, boss = np.asarray(s.en_alive), np.asarray(s.en_boss)
    speed = np.asarray(s.en_proj_speed)
    assert speed[alive & boss].min() >= 11.0 and speed[alive & ~boss].max() <= 6.0
    s, _ = _many(**(over | {"boss_proj_speed": ()}))
    assert np.asarray(s.en_proj_speed)[np.asarray(s.en_alive)].max() <= 6.0


def test_splitters_and_spawners_are_plain_enemies():
    s, cfg = _many(512, split_room_prob=1.0, split_prob=0.5, spawner_prob=0.5,
                   cling_prob=0.3, worm_prob=0.3, orbit_prob=0.2)
    alive = np.asarray(s.en_alive)
    split, spawner = np.asarray(s.en_split) > 0, np.asarray(s.en_spawn_gap) > 0
    plain = (alive & ~np.asarray(s.en_boss) & (np.asarray(s.en_link) == C.LINK_NONE)
             & (np.asarray(s.en_cling) < 0))
    assert split.sum() > 200 and spawner.sum() > 200
    assert not ((split | spawner) & ~plain).any() and not (split & spawner).any()
    assert not (split & (np.asarray(s.en_guard) == C.GUARD_NEVER)).any()
    off, _ = _many(64, split_room_prob=0.0, spawner_prob=0.0)
    assert not np.asarray(off.en_split).any() and not np.asarray(off.en_spawn_gap).any()


def _split_room(enemies, **over):
    """A tear about to hit (and kill) the enemy at tile (10, 4); -> the state after a step."""
    s = scene(enemies, player=(3, 4))
    s = s._replace(te_alive=s.te_alive.at[0].set(True), te_pos=s.te_pos.at[0].set(at(10, 4)),
                   te_life=s.te_life.at[0].set(10.0), te_damage=s.te_damage.at[0].set(100.0))
    return run(s, [(0, 0)], cfg=dataclasses.replace(OPEN, **over))


def test_a_splitter_leaves_its_children_and_the_room_is_not_cleared_until_they_die():
    s, out = _split_room([dict(col=10, row=4, speed=0.0, split=3, child_hp=4.0)])
    alive = np.asarray(s.en_alive)
    assert alive.sum() == 3 and not out[-1][3]["cleared"]
    assert np.allclose(np.asarray(s.en_hp)[alive], 4.0)
    assert np.linalg.norm(np.asarray(s.en_pos)[alive] - np.asarray(at(10, 4)), axis=-1).max() < 30
    assert not np.asarray(s.en_split)[alive].any()          # children don't split again
    s = s._replace(en_hp=jnp.zeros(C.E_MAX), en_alive=jnp.zeros(C.E_MAX, bool))
    _, out = run(s, [(0, 0)])
    assert out[-1][3]["cleared"]


def test_children_that_do_not_fit_are_skipped():
    # Sixteen enemies: the one that dies frees one slot for its three children.
    others = [dict(col=1 + i % 13, row=1 + 6 * (i // 13), speed=0.0) for i in range(C.E_MAX - 1)]
    s, _ = _split_room([dict(col=10, row=4, speed=0.0, split=3, child_hp=4.0), *others])
    assert int(s.en_alive.sum()) == C.E_MAX
    assert int((s.en_hp[s.en_alive] == 4.0).sum()) == 1


def test_a_spawner_puts_out_children_up_to_its_total():
    s = scene([dict(col=11, row=4, speed=0.0, spawn_gap=6.0, spawn_t=6.0, summons=3,
                    child_hp=4.0, arch=C.ARCH_CHASER)], player=(2, 4))
    s, out = run(s, [(0, 0)] * 2)
    assert int(s.en_alive.sum()) == 1
    s, out = run(s, [(0, 0)] * 2)
    assert int(s.en_alive.sum()) == 2
    s, out = run(s, [(0, 0)] * 15)
    assert int(s.en_alive.sum()) == 4 and int(s.en_summons[0]) == 0
    s = s._replace(en_alive=s.en_alive.at[0].set(False))      # the spawner dies
    _, out = run(s, [(0, 0)])
    assert not out[-1][3]["cleared"]
