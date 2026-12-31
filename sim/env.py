"""`reset` and `step` for one room (SPEC §11.2): pure functions, jit- and vmap-safe.

    state, obs = reset(key, cfg)
    state, obs, reward, done, info = step(state, action, key, cfg)

`action` is an int32 array (2,): (move, shoot) head indices from `bridge/schema.py`.
One step holds the action for DECISION_INTERVAL game updates, like the bridge.
Batch with `jax.vmap(step, in_axes=(0, 0, 0, None))`; `cfg` is static.

Order inside one game update: player moves, player fires, tears fly and hit,
enemies act and move, projectiles fly, then contact/projectile damage to the player.
"""

from __future__ import annotations

from functools import partial

import jax
import jax.numpy as jnp

from bridge import pathing
from bridge import schema as S
from sim import config as C
from sim import room as R
from sim.obs import observe
from sim.state import State

_MOVE_UNIT = jnp.array([(dx / max((dx * dx + dy * dy) ** 0.5, 1.0),
                         dy / max((dx * dx + dy * dy) ** 0.5, 1.0)) for dx, dy in S.MOVE_VEC],
                       jnp.float32)
_SHOOT_UNIT = jnp.array(S.SHOOT_VEC, jnp.float32)
F32 = jnp.float32
DEFAULT_CFG = C.SimConfig()


def _uniform(key, rng, shape=()):
    return jax.random.uniform(key, shape, F32, minval=rng[0], maxval=rng[1])


# --------------------------------------------------------------------------- reset

def _pick_tiles(key, valid: jax.Array, n: int) -> jax.Array:
    """n random tile centers (n, 2) among `valid` (H, W), with replacement."""
    logits = jnp.where(valid.reshape(-1), 0.0, -1e9)
    idx = jax.random.categorical(key, logits, shape=(n,))
    w = valid.shape[1]
    row, col = idx // w, idx % w
    return jnp.stack([col, row], -1).astype(F32) * C.TILE


@partial(jax.jit, static_argnames="cfg")
def reset(key: jax.Array, cfg: C.SimConfig = DEFAULT_CFG, prev: State | None = None,
          carry: jax.Array | bool = False) -> tuple[State, dict]:
    """A fresh room. With `prev` and where `carry`: the next room of `prev`'s sequence, with
    the same player (`_carry_player`)."""
    ks = jax.random.split(key, 20)
    tiles, layout, corridor, cling_side, islets = R.random_layout(ks[0], cfg)
    tiles, spike_phase = _cycling_spikes(tiles, jax.random.fold_in(key, 28), cfg)
    tile_hp = jnp.where(tiles == C.POOP, C.POOP_HITS,
                        jnp.where(tiles == C.FIRE, C.FIRE_HP, 0.0)).astype(F32)
    walk, fly, shot = R.solid_masks(tiles)
    floor = tiles == C.FLOOR

    pl_ok = floor & ~islets                    # not on a door's islet in a lake
    pl_pos = _pick_tiles(ks[1], jnp.where(pl_ok.any(), pl_ok, floor), 1)[0]
    pc, pr = R.tile_of(pl_pos)
    start = jnp.zeros_like(floor).at[pr, pc].set(True)
    reach = R.flood(start, ~walk)

    rows = jnp.arange(tiles.shape[0])[:, None]
    cols = jnp.arange(tiles.shape[1])[None, :]
    tdist = jnp.hypot(cols - pc, rows - pr)
    far = tdist >= cfg.spawn_min_dist
    # Walkers and shooters only where the player can get to them; flyers anywhere open.
    walker_ok = reach & far & floor
    walker_ok = jnp.where(walker_ok.any(), walker_ok, reach)
    flyer_ok = (floor | (tiles == C.PIT)) & far
    flyer_ok = jnp.where(flyer_ok.any(), flyer_ok, walker_ok)

    E = C.E_MAX
    big = layout > 0
    kb = jax.random.split(jax.random.fold_in(key, 8), 4)
    n = jax.random.randint(ks[2], (), cfg.n_enemies[0], cfg.n_enemies[1] + 1)
    n = jnp.minimum(n + big * jax.random.randint(kb[0], (), cfg.extra_enemies_big[0],
                                                 cfg.extra_enemies_big[1] + 1), E)
    alive = jnp.arange(E) < n
    arch = jax.random.categorical(ks[3], jnp.log(jnp.array(cfg.arch_probs, F32)), shape=(E,))
    # Corridor rooms: Hosts (stationary NEAR-guarded shooters; the guard is set below).
    host = corridor & (jax.random.uniform(jax.random.fold_in(key, 21), (E,))
                       < cfg.corridor_host_prob)
    arch = jnp.where(host, C.ARCH_SHOOTER, arch)
    flying = arch == C.ARCH_FLY
    jitter = jax.random.uniform(ks[4], (E, 2), F32, -8.0, 8.0)
    # Wanderers start far off (around a corner in an L) when the room allows it.
    wander_ok = walker_ok & (tdist >= cfg.wanderer_far)
    wander_ok = jnp.where(wander_ok.any(), wander_ok, walker_ok)
    wanderer = arch == C.ARCH_WANDERER
    far_spawn = wanderer | host
    en_pos = jnp.where(flying[:, None], _pick_tiles(ks[5], flyer_ok, E),
                       jnp.where(far_spawn[:, None], _pick_tiles(kb[1], wander_ok, E),
                                 _pick_tiles(ks[6], walker_ok, E))) + jitter
    # v1.14: some shooters stand across a lake: floor the player can't walk to, in a straight
    # line of fire (at most 3 tiles, below the shortest range) from floor it can (v1.16:
    # before, being within 4 tiles was enough, and some could never be hit).
    kv = jax.random.split(jax.random.fold_in(key, 40), 20)
    across = floor & ~reach & R.firing_spots(reach, shot, 3) & far & ~islets
    stranded = ((arch == C.ARCH_SHOOTER) & ~host & across.any()
                & (jax.random.uniform(kv[0], (E,)) < cfg.stranded_prob)
                & (cfg.lake_prob > 0))
    en_pos = jnp.where(stranded[:, None], _pick_tiles(kv[1], across, E) + jitter, en_pos)
    speed = jnp.where(flying, _uniform(ks[7], cfg.fly_speed, (E,)),
                      _uniform(ks[8], cfg.chaser_speed, (E,)))
    speed = jnp.where(arch == C.ARCH_SHOOTER, 0.0, speed)
    hp = _uniform(ks[9], cfg.enemy_hp, (E,))
    hopper = arch == C.ARCH_HOPPER
    speed = jnp.where(hopper, 0.0, speed)          # hoppers only move while hopping
    kh = jax.random.split(jax.random.fold_in(key, 3), 6)
    period = jnp.where(hopper, _uniform(kh[0], cfg.hop_rest, (E,)),
                       _uniform(ks[10], cfg.shot_period, (E,)))
    telegraph = _uniform(ks[11], cfg.telegraph, (E,))
    # First shot somewhere in the first period, but never before its telegraph shows;
    # first hop somewhere in the first rest.
    u = jax.random.uniform(ks[12], (E,), F32)
    timer = jnp.where(hopper, 5.0 + u * period, telegraph + 5.0 + u * period)

    # Bosses and champions: flags the sim doesn't model beyond extra HP.
    kx = jax.random.split(jax.random.fold_in(key, 4), 12)
    boss = jax.random.uniform(kx[0], (E,)) < cfg.boss_prob
    champ = jax.random.uniform(kx[1], (E,)) < cfg.champion_prob
    boss_room = jnp.bool_(False)
    if cfg.boss_companion_probs:              # v1.19: a boss room holds fewer enemies
        boss_room = (boss & alive).any()
        alive, boss, champ = _boss_room(boss_room, alive, boss, champ,
                                        jax.random.fold_in(key, 50), cfg)
    # v1.21: some bosses fly along a wall (shooters too); the rest of their moves stay.
    ko = jax.random.split(jax.random.fold_in(key, 63), 3)
    patrol = boss & (jax.random.uniform(ko[0], (E,)) < cfg.boss_patrol_prob)
    arch = jnp.where(patrol & (arch != C.ARCH_SHOOTER), C.ARCH_FLY, arch)
    flying, hopper, wanderer = flying | patrol, hopper & ~patrol, wanderer & ~patrol
    hp = hp * jnp.where(boss, _uniform(kx[2], cfg.boss_hp_mult, (E,)), 1.0)
    kq = jax.random.split(jax.random.fold_in(key, 10), 8)
    radius = jnp.where(boss, _uniform(kq[0], cfg.boss_radius, (E,)),
                       _uniform(jax.random.fold_in(key, 1), cfg.enemy_radius, (E,)))
    hp = hp * jnp.where(champ, _uniform(kx[3], cfg.champion_hp_mult, (E,)), 1.0)
    soul = jnp.where(jax.random.uniform(kx[4], ()) < cfg.soul_prob,
                     jax.random.randint(kx[5], (), cfg.soul[0], cfg.soul[1] + 1), 0)
    has_active = jax.random.uniform(kx[6], ()) < cfg.active_prob
    active_max = jax.random.randint(kx[7], (), 1, 7)
    active_charge = jax.random.randint(kx[8], (), 0, active_max + 1)
    narrow = (layout == 0) & (jax.random.uniform(kx[9], ()) < cfg.shape_narrow_prob)
    shape = jnp.where(narrow, jnp.array(C.NARROW_SHAPES)[jax.random.randint(
        kx[10], (), 0, len(C.NARROW_SHAPES))], jnp.array(C.LAYOUT_SHAPES)[layout])
    frame0 = jax.random.randint(kx[11], (), cfg.start_frame[0], cfg.start_frame[1] + 1)

    # Shot patterns: one aimed shot, an aimed spread, or a ring burst.
    kp = jax.random.split(jax.random.fold_in(key, 6), 4)
    pattern = jax.random.categorical(kp[0], jnp.log(jnp.array(cfg.shot_pattern_probs, F32)),
                                     shape=(E,))
    ring = pattern == 2
    n_shots = jnp.where(pattern == 0, 1, jnp.where(
        ring, jax.random.randint(kp[1], (E,), cfg.ring_shots[0], cfg.ring_shots[1] + 1),
        jax.random.randint(kp[2], (E,), cfg.spread_shots[0], cfg.spread_shots[1] + 1)))
    boss_n = jnp.where(ring, jax.random.randint(kq[1], (E,), cfg.boss_ring_shots[0],
                                                cfg.boss_ring_shots[1] + 1),
                       jax.random.randint(kq[2], (E,), cfg.boss_spread_shots[0],
                                          cfg.boss_spread_shots[1] + 1))
    n_shots = jnp.where(boss & (pattern > 0), boss_n, n_shots)
    spread = _uniform(kp[3], cfg.spread_angle, (E,))

    # Armed movers: anything but shooters and wanderers may also carry a gun.
    can_arm = (arch != C.ARCH_SHOOTER) & (arch != C.ARCH_WANDERER)
    armed = can_arm & (jax.random.uniform(kq[3], (E,)) < jnp.where(
        boss, cfg.boss_armed_prob, cfg.armed_prob))
    gun_period = _uniform(kq[4], cfg.shot_period, (E,))
    gun_t = telegraph + 5.0 + jax.random.uniform(kq[5], (E,), F32) * gun_period

    # Chargers wander on the axes and charge when the player lines up; `period` is the
    # rest after a charge, `timer` the rest left.
    kg = jax.random.split(jax.random.fold_in(key, 7), 14)
    charger = arch == C.ARCH_CHARGER
    speed = jnp.where(charger, _uniform(kg[0], cfg.charger_speed, (E,)), speed)
    speed = jnp.where(wanderer, _uniform(kb[2], cfg.wanderer_speed, (E,)), speed)
    speed = jnp.where(patrol, _uniform(ko[1], cfg.boss_patrol_speed, (E,)), speed)
    # v1.12: some chargers dash aimed at the player (any direction), some of those
    # (ambushers) start underground and hide there between dashes.
    ka = jax.random.split(jax.random.fold_in(key, 24), 6)
    ambush = charger & (jax.random.uniform(ka[0], (E,)) < cfg.ambush_prob)
    aimed = ambush | (charger & (jax.random.uniform(ka[1], (E,)) < cfg.dasher_prob))
    period = jnp.where(charger, jnp.where(aimed, _uniform(ka[2], cfg.dash_rest, (E,)),
                                          _uniform(kg[1], cfg.charge_rest, (E,))), period)
    timer = jnp.where(charger, u * period, timer)
    cardinals = jnp.array(C.CARDINALS, F32)
    en_dir = cardinals[jax.random.randint(kg[2], (E,), 0, 4)]

    # Guards: NEAR only on shooters (Host stands still), and enemy 0 is always killable.
    guard = jax.random.categorical(kg[3], jnp.log(jnp.array(cfg.guard_probs, F32)), shape=(E,))
    guard = jnp.where((guard == C.GUARD_NEAR) & (arch != C.ARCH_SHOOTER), C.GUARD_TIMED, guard)
    guard = jnp.where((jnp.arange(E) == 0) & (guard == C.GUARD_NEVER), C.GUARD_NONE, guard)
    guard = jnp.where(host, C.GUARD_NEAR, guard)
    # Nobody can walk up to a stranded one to open it.
    guard = jnp.where(stranded & (guard == C.GUARD_NEAR), C.GUARD_TIMED, guard)
    # A boss room's bosses can be killed: nothing else may be there to make the room count.
    guard = jnp.where(boss_room & boss & (guard == C.GUARD_NEVER), C.GUARD_NONE, guard)
    gopen = _uniform(kg[4], cfg.guard_open, (E,))
    gclosed = _uniform(kg[5], cfg.guard_closed, (E,))
    open0 = (guard == C.GUARD_TIMED) & (jax.random.uniform(kg[6], (E,)) < 0.5)
    gtimer = jnp.where(guard == C.GUARD_TIMED,
                       jax.random.uniform(kg[7], (E,), F32) * jnp.where(open0, gopen, gclosed),
                       0.0)
    counts = alive & (guard != C.GUARD_NEVER)        # what the clear (and reward scale) needs

    # Boss movesets: each boss knows some of slam / dash / burst / summon (bursts need a
    # gun), at least one; slams are intangible in the air, like a ghost hopper's hops.
    km = jax.random.split(jax.random.fold_in(key, 12), 10)
    NM = len(C.BOSS_MOVES)
    know = jax.random.uniform(km[0], (E, NM)) < jnp.array(cfg.boss_move_probs, F32)
    know = know.at[:, 2].set(know[:, 2] & (armed | (arch == C.ARCH_SHOOTER)))
    know = know.at[:, 0].set(know[:, 0] | ~know.any(1))
    moves = jnp.where(boss, (know * (1 << jnp.arange(NM))).sum(1), 0).astype(jnp.int32)
    slams = boss & ((moves & 1) > 0)
    base_t = _uniform(km[1], cfg.boss_base_time, (E,))
    mtimer = jax.random.uniform(km[2], (E,), F32) * base_t
    summons = jax.random.randint(km[3], (E,), cfg.boss_summons[0], cfg.boss_summons[1] + 1)
    hop_dur = jnp.where(boss, _uniform(km[4], cfg.boss_slam_air, (E,)),
                        _uniform(kh[1], cfg.hop_duration, (E,)))
    hop_range = jnp.where(boss, _uniform(km[5], cfg.boss_slam_range, (E,)),
                          _uniform(kh[2], cfg.hop_range, (E,)))
    aim_err = jnp.where(boss, _uniform(km[6], cfg.boss_slam_aim_error, (E,)),
                        _uniform(kh[3], cfg.hop_aim_error, (E,)))
    charge_speed = jnp.where(boss, _uniform(km[7], cfg.boss_dash_speed, (E,)),
                             jnp.where(aimed, _uniform(ka[3], cfg.dash_speed, (E,)),
                                       _uniform(kg[10], cfg.charge_speed, (E,))))
    ambush, aimed = ambush & ~boss, aimed & ~boss

    # Creep: trails behind some walking enemies, and puddles on some floors.
    kc = jax.random.split(jax.random.fold_in(key, 9), 12)
    kind_logits = jnp.log(jnp.array(cfg.creep_kind_probs, F32))
    walker = ~flying & (arch != C.ARCH_SHOOTER)
    trails = walker & (jax.random.uniform(kc[0], (E,)) < cfg.creep_enemy_prob)
    en_creep = jnp.where(trails, jax.random.categorical(kc[1], kind_logits, shape=(E,)), -1)
    en_creep_cd = jax.random.uniform(kc[2], (E,), F32) * C.CREEP_TRAIL_EVERY
    en_creep_size = _uniform(kc[3], cfg.creep_trail_radius, (E,))
    CM = C.C_MAX
    n_pud = jnp.where(jax.random.uniform(kc[4], ()) < cfg.puddle_prob,
                      jax.random.randint(kc[5], (), cfg.puddles[0], cfg.puddles[1] + 1), 0)
    pud_ok = floor & (tdist >= 2.0)
    pud_ok = jnp.where(pud_ok.any(), pud_ok, floor)
    cr_alive = jnp.arange(CM) < n_pud
    cr_pos = _pick_tiles(kc[6], pud_ok, CM) + jax.random.uniform(kc[7], (CM, 2), F32, -10.0, 10.0)
    cr_radius = _uniform(kc[8], cfg.puddle_radius, (CM,))
    cr_kind = jax.random.categorical(kc[9], kind_logits, shape=(CM,))

    # Lasers and bombs (v1.9). Laser enemies (and bosses with the laser move) telegraph
    # longer; their first shot is re-timed to that telegraph.
    kz = jax.random.split(jax.random.fold_in(key, 14), 12)
    shooter_a = arch == C.ARCH_SHOOTER
    laser = ~boss & jnp.where(shooter_a, jax.random.uniform(kz[0], (E,)) < cfg.laser_shooter_prob,
                              armed & (jax.random.uniform(kz[1], (E,)) < cfg.laser_armed_prob))
    boss_laser = boss & ((moves & (1 << C.BOSS_MOVES.index(C.MOVE_LASER))) > 0)
    l_tel = _uniform(kz[2], cfg.laser_telegraph, (E,))
    telegraph = jnp.where(laser | boss_laser, l_tel, telegraph)
    timer = jnp.where(laser & shooter_a, telegraph + 5.0 + u * period, timer)
    gun_t = jnp.where(laser & armed, telegraph + 5.0
                      + jax.random.uniform(kz[3], (E,), F32) * gun_period, gun_t)
    lcard = jax.random.uniform(kz[4], (E,)) < cfg.laser_cardinal_prob
    lhalf = jnp.where(jax.random.uniform(kz[5], (E,)) < cfg.laser_thick_prob,
                      C.LASER_HALF_THICK, C.LASER_HALF_THIN).astype(F32)
    bomber = ((armed | shooter_a) & ~laser
              & (jax.random.uniform(kz[6], (E,)) < cfg.bomber_prob))
    explode = flying & ~boss & (jax.random.uniform(kz[7], (E,)) < cfg.explode_prob)
    walks = (arch == C.ARCH_CHASER) | (arch == C.ARCH_HOPPER) | charger
    explode = explode | (walks & ~boss & (jax.random.uniform(kv[2], (E,))
                                          < cfg.explode_walker_prob))
    LM, BM = C.LZ_MAX, C.BM_MAX

    # v1.14 triggered emitters and wall-clingers. Both attack through `en_trig` only: no
    # gun, timed laser, bomb or guard. Clingers replace the room's first enemies, never a boss.
    nc = jax.random.randint(kv[3], (), cfg.clingers[0], cfg.clingers[1] + 1)
    cling = (cling_side >= 0) & alive & ~boss & (jnp.arange(E) < nc)
    crawl = cling & (jax.random.uniform(kv[4], (E,)) < cfg.cling_crawl_prob)
    may_trig = (shooter_a & ~host) | (arch == C.ARCH_CHASER) | wanderer
    trig = cling | (may_trig & ~boss & (jax.random.uniform(kv[5], (E,)) < cfg.trig_prob))
    t_laser = jax.random.uniform(kv[6], (E,)) < jnp.where(cling, cfg.cling_laser_prob,
                                                          cfg.trig_laser_prob)
    beams = jnp.array([1, 2, 4])[jax.random.categorical(
        kv[7], jnp.log(jnp.array(cfg.trig_beam_probs, F32)), shape=(E,))]
    beams = jnp.where(t_laser, jnp.where(cling, 1, beams), 0).astype(jnp.int32)
    explode = explode & ~(trig & (beams > 0))          # an emitter's type says what it fires
    wdur = _uniform(kv[8], cfg.trig_wind, (E,))
    wdur = jnp.where(t_laser, jnp.maximum(wdur, cfg.trig_wind_laser_min), wdur)
    lay_h, lay_w = jnp.asarray(R._LAYOUT_HW)[layout]
    side = jnp.maximum(cling_side, 0)
    end = jnp.where(side == C.CLING_BOTTOM, lay_h - 1, lay_w - 1) * C.TILE
    across_c = jnp.where((side == C.CLING_TOP) | (side == C.CLING_LEFT), C.CLING_OFFSET,
                         end - C.CLING_OFFSET)
    along_n = jnp.where(side <= C.CLING_BOTTOM, lay_w, lay_h)
    along_c = C.TILE * (1.0 + jax.random.uniform(kv[9], (E,), F32) * (along_n - 3))
    c_pos = jnp.where(side <= C.CLING_BOTTOM,
                      jnp.stack([along_c, jnp.broadcast_to(across_c, (E,))], -1),
                      jnp.stack([jnp.broadcast_to(across_c, (E,)), along_c], -1))
    en_pos = jnp.where(cling[:, None], c_pos, en_pos)
    hp = jnp.where(cling, _uniform(kv[11], cfg.enemy_hp, (E,)), hp)
    radius = jnp.where(cling, _uniform(kv[12], cfg.cling_radius, (E,)), radius)
    speed = jnp.where(cling, jnp.where(crawl, _uniform(kv[13], cfg.cling_crawl_speed, (E,)),
                                       _uniform(kv[14], cfg.cling_track_speed, (E,))), speed)
    arch = jnp.where(cling, C.ARCH_SHOOTER, arch)
    shooter_a = arch == C.ARCH_SHOOTER
    champ, moves = champ & ~cling, jnp.where(cling, 0, moves)
    hopper, slams, ambush, aimed = hopper & ~cling, slams & ~cling, ambush & ~cling, aimed & ~cling
    flying = jnp.where(cling, True, flying)            # as logged: creeps report flying
    explode, en_creep = explode & ~cling, jnp.where(cling, -1, en_creep)
    guard = jnp.where(trig, C.GUARD_NONE, guard)
    open0 = open0 & ~trig
    armed, laser, bomber = armed & ~trig, laser & ~trig, bomber & ~trig
    if cfg.laser_lock:
        laser = laser & ~hopper                            # they'd fire without a charge
    # The observer must see the attack start when the line is fixed: not Host-like ones
    # (attacking while open) and chargers (attacking while they dash).
    shown = (laser & ~explode & (guard != C.GUARD_NEAR) & (arch != C.ARCH_CHARGER)
             & (jax.random.uniform(jax.random.fold_in(key, 60), (E,)) < cfg.laser_shown_prob))
    ring = ring & ~trig
    n_shots = jnp.where(trig, jnp.minimum(n_shots, 5), n_shots)
    period = jnp.where(trig, _uniform(kv[15], cfg.trig_rest, (E,)), period)
    timer = jnp.where(trig, 10.0 + jax.random.uniform(kv[16], (E,), F32) * period, timer)
    counts = alive & (guard != C.GUARD_NEVER)

    hearts = jax.random.randint(ks[13], (), cfg.hearts[0], cfg.hearts[1] + 1)
    max_hearts = jnp.maximum(hearts + 2 * jax.random.randint(ks[14], (), 0, 3), 2)
    max_hearts = max_hearts + (max_hearts % 2)

    proj_speed = _uniform(jax.random.fold_in(key, 2), cfg.proj_speed, (E,))
    if cfg.boss_proj_speed:
        proj_speed = jnp.where(boss, _uniform(jax.random.fold_in(key, 51), cfg.boss_proj_speed,
                                              (E,)), proj_speed)

    P, T = C.P_MAX, C.T_MAX
    z2 = lambda k: jnp.zeros((k, 2), F32)  # noqa: E731
    state = State(
        tiles=tiles, tile_hp=tile_hp,
        pl_pos=pl_pos, pl_vel=jnp.zeros(2, F32),
        pl_hearts=hearts, pl_max_hearts=max_hearts, pl_iframes=jnp.int32(0),
        pl_fire_cd=F32(0.0),
        pl_speed=_uniform(ks[15], cfg.speed), pl_fire_delay=_uniform(ks[16], cfg.fire_delay),
        pl_shot_speed=_uniform(ks[17], cfg.shot_speed),
        pl_range=_uniform(ks[18], cfg.tear_range), pl_damage=_uniform(ks[19], cfg.damage),
        pl_soul=soul.astype(jnp.int32),
        pl_radius=_uniform(jax.random.fold_in(key, 5), cfg.player_radius),
        pl_active=jnp.where(has_active, 105, 0).astype(jnp.int32),  # any id: input only
        pl_active_charge=active_charge.astype(jnp.int32),
        pl_active_max=active_max.astype(jnp.int32),
        prev_move=jnp.int32(0), prev_shoot=jnp.int32(0),
        pl_path=jnp.zeros(4, F32), pl_pdist=pathing.FAR,
        pl_explosive=jax.random.uniform(jax.random.fold_in(key, 30), ()) < cfg.explosive_prob,
        en_born=jnp.full(E, frame0, jnp.int32), en_code=jnp.full(E, -1, jnp.int32),
        en_since=jnp.zeros(E, F32), en_baxis=z2(E), en_fired=jnp.zeros(E, bool),
        rooms_left=jax.random.randint(jax.random.fold_in(key, 29), (), cfg.seq_rooms[0],
                                      cfg.seq_rooms[1] + 1).astype(jnp.int32),
        frame0=frame0.astype(jnp.int32), spike_phase=spike_phase,
        en_alive=alive, en_arch=arch.astype(jnp.int32), en_pos=en_pos, en_vel=z2(E),
        en_radius=radius,
        en_hp=hp, en_max_hp=hp, en_speed=speed, en_flying=flying,
        en_timer=timer, en_period=period, en_telegraph=telegraph,
        en_proj_speed=proj_speed,
        en_hop_left=jnp.zeros(E, F32),
        en_hop_dur=hop_dur, en_hop_range=hop_range, en_aim_err=aim_err,
        en_ghost=(hopper & (jax.random.uniform(kh[4], (E,)) < cfg.hop_ghost_prob)) | slams,
        en_hop_height=_uniform(kh[5], cfg.hop_height, (E,)),
        en_boss=boss, en_champion=champ,
        en_n_shots=n_shots, en_spread=spread, en_ring=ring,
        en_armed=armed, en_gun_t=gun_t, en_gun_period=gun_period,
        en_guard=guard.astype(jnp.int32), en_open=open0, en_gtimer=gtimer,
        en_gopen=gopen, en_gclosed=gclosed,
        en_gtrigger=_uniform(kg[8], cfg.guard_trigger, (E,)),
        en_dir=en_dir, en_dash=jnp.zeros(E, F32),
        en_turn=_uniform(kg[9], cfg.wander_turn, (E,)),
        en_charge_speed=charge_speed,
        en_align=jnp.where(crawl, 1e4, jnp.where(
            trig, _uniform(kv[17], cfg.trig_align, (E,)),
            _uniform(kg[11], cfg.charge_align, (E,)))),
        en_charge_range=_uniform(kg[12], cfg.charge_range, (E,)),
        en_creep=en_creep.astype(jnp.int32), en_creep_cd=en_creep_cd,
        en_creep_size=en_creep_size,
        en_moves=moves, en_move=jnp.zeros(E, jnp.int32), en_mnext=jnp.zeros(E, jnp.int32),
        en_mtimer=mtimer, en_mcount=jnp.zeros(E, F32), en_summons=summons.astype(jnp.int32),
        en_laser=laser, en_lcard=lcard, en_lhalf=lhalf, en_bomber=bomber, en_explode=explode,
        en_shown=shown, en_locked=jnp.zeros(E, bool),
        en_parent=jnp.full(E, -1, jnp.int32), en_link=jnp.zeros(E, jnp.int32),
        en_gap=jnp.where(ambush, _uniform(ka[4], cfg.ambush_emerge, (E,)), 0.0),
        en_orbit=jnp.zeros(E, F32), en_ospeed=jnp.zeros(E, F32),
        en_burrow=jnp.zeros(E, bool), en_under=ambush,
        en_btimer=jnp.where(ambush, _uniform(ka[5], cfg.ambush_hidden, (E,)), 0.0),
        en_aimed=aimed, en_ambush=ambush,
        en_trig=trig, en_wind=jnp.zeros(E, F32), en_wdur=wdur, en_hold=jnp.zeros(E, F32),
        en_tdir=z2(E), en_beams=beams,
        en_cling=jnp.where(cling, side, -1).astype(jnp.int32), en_crawl=crawl,
        en_patrol=jnp.where(patrol, jax.random.randint(ko[2], (E,), 0, 4), -1).astype(jnp.int32),
        en_lob=jnp.zeros(E, bool),
        en_split=jnp.zeros(E, jnp.int32), en_child_hp=jnp.zeros(E, F32),
        en_spawn_gap=jnp.zeros(E, F32), en_spawn_t=jnp.zeros(E, F32),
        en_proc=(shooter_a | armed) & ~trig & jax.random.bernoulli(
            jax.random.fold_in(key, 27), jnp.where(boss, cfg.proc_boss_prob, cfg.proc_prob)),
        lz_alive=jnp.zeros(LM, bool), lz_pos=z2(LM), lz_ang=jnp.zeros(LM, F32),
        lz_len=jnp.zeros(LM, F32), lz_half=jnp.zeros(LM, F32), lz_life=jnp.zeros(LM, F32),
        lz_dmg=jnp.zeros(LM, jnp.int32), lz_turn=jnp.zeros(LM, F32),
        lz_follow=jnp.zeros(LM, bool), lz_wait=jnp.zeros(LM, F32), lz_left=jnp.zeros(LM, F32),
        lz_seen=jnp.full(LM, C.LASER_UNSEEN, F32), lz_rate=jnp.zeros(LM, F32),
        bm_alive=jnp.zeros(BM, bool), bm_pos=z2(BM), bm_age=jnp.zeros(BM, F32),
        bm_fuse=jnp.zeros(BM, F32), bm_dmg=jnp.zeros(BM, jnp.int32),
        cr_alive=cr_alive, cr_pos=jnp.where(cr_alive[:, None], cr_pos, 0.0),
        cr_radius=jnp.where(cr_alive, cr_radius, 0.0),
        cr_life=jnp.where(cr_alive, C.PUDDLE_LIFE, 0.0).astype(F32),
        cr_kind=cr_kind.astype(jnp.int32),
        creep_slow=_uniform(kc[10], cfg.creep_slow),
        pr_alive=jnp.zeros(P, bool), pr_pos=z2(P), pr_vel=z2(P),
        pr_radius=jnp.zeros(P, F32), pr_life=jnp.zeros(P, jnp.int32),
        pr_height=jnp.zeros(P, F32), pr_fall_speed=jnp.zeros(P, F32),
        pr_fall_accel=jnp.zeros(P, F32), pr_curved=jnp.zeros(P, bool),
        pr_homing=jnp.zeros(P, bool), pr_turn=jnp.zeros(P, F32), pr_boom=jnp.zeros(P, bool),
        te_alive=jnp.zeros(T, bool), te_pos=z2(T), te_vel=z2(T),
        te_life=jnp.zeros(T, F32), te_damage=jnp.zeros(T, F32),
        frame=frame0.astype(jnp.int32), steps=jnp.int32(0), dry=jnp.int32(0),
        room_hp=jnp.sum(jnp.where(counts, hp, 0.0)),
        room_shape=shape.astype(jnp.int32),
    )
    if _lobs(cfg):
        state = _lobbers(state, jax.random.fold_in(key, 32), cfg)
    state = _link_up(state, jax.random.fold_in(key, 15), cfg)
    if _offspringing(cfg):
        state = _breeders(state, jax.random.fold_in(key, 52), cfg)
    if prev is not None:
        state = _carry_player(state, prev, carry, jax.random.fold_in(key, 31), cfg)
    path, pdist = path_hint(state)
    state = track(state._replace(pl_path=path, pl_pdist=pdist))
    return state, observe(state)


def _wrap(deg):
    """An angle in degrees brought into [-180, 180)."""
    return (deg + 180.0) % 360.0 - 180.0


def _beams_turn(cfg: C.SimConfig) -> bool:
    """Are there beams that turn at all? Known when compiling: off costs nothing."""
    return cfg.beam_follow_prob > 0 or cfg.beam_spin_prob > 0 or sum(cfg.boss_beam_probs[1:]) > 0


def _lobs(cfg: C.SimConfig) -> bool:
    """Are there lobbed exploding shots at all? Known when compiling: off costs nothing."""
    return cfg.lob_prob > 0 or cfg.boss_lob_prob > 0


def _lobbers(s: State, key, cfg) -> State:
    """Make some of the enemies that shoot throw single lobbed shots that explode."""
    k = jax.random.split(key, 2)
    lob = (((s.en_arch == C.ARCH_SHOOTER) | s.en_armed) & ~s.en_trig & ~s.en_laser & ~s.en_bomber
           & (jax.random.uniform(k[0], (C.E_MAX,))
              < jnp.where(s.en_boss, cfg.boss_lob_prob, cfg.lob_prob)))
    return s._replace(
        en_lob=lob, en_n_shots=jnp.where(lob, 1, s.en_n_shots), en_ring=s.en_ring & ~lob,
        en_proc=s.en_proc & ~lob,
        en_proj_speed=jnp.where(lob, _uniform(k[1], cfg.lob_speed, (C.E_MAX,)), s.en_proj_speed))


def _boss_room(room, alive, boss, champ, key, cfg):
    """Where `room`: the first slots are its bosses, the next ones its other enemies, the
    rest empty. -> (alive, boss, champion)."""
    k = jax.random.split(key, 2)
    pick = lambda kk, p: jax.random.categorical(kk, jnp.log(jnp.array(p, F32)))  # noqa: E731
    nb = 1 + pick(k[0], cfg.boss_count_probs or (1.0,))
    most = max(cfg.n_enemies[1], 1)
    nb = jnp.minimum(nb, most)
    total = jnp.minimum(nb + pick(k[1], cfg.boss_companion_probs), min(most, C.E_MAX))
    idx = jnp.arange(C.E_MAX)
    return (jnp.where(room, idx < total, alive), jnp.where(room, idx < nb, boss),
            champ & ~(room & (idx < nb)))


def _offspringing(cfg: C.SimConfig) -> bool:
    """Are there splitters or spawners at all? Known when compiling: off costs nothing."""
    return cfg.split_room_prob > 0 or cfg.spawner_prob > 0


def _breeders(s: State, key, cfg) -> State:
    """Make some non-boss enemies leave children when they die, and some put them out."""
    E = C.E_MAX
    k = jax.random.split(key, 8)
    plain = s.en_alive & ~s.en_boss & (s.en_link == C.LINK_NONE) & (s.en_cling < 0)
    kill = plain & (s.en_guard != C.GUARD_NEVER)
    split = (kill & (jax.random.uniform(k[0], ()) < cfg.split_room_prob)
             & (jax.random.uniform(k[1], (E,)) < cfg.split_prob))
    n = 1 + jax.random.categorical(
        k[2], jnp.log(jnp.array(cfg.split_children_probs, F32)), shape=(E,))
    n = jnp.where(split, n, 0).astype(jnp.int32)
    spawner = plain & ~split & (jax.random.uniform(k[3], (E,)) < cfg.spawner_prob)
    gap = jnp.where(spawner, _uniform(k[4], cfg.spawn_period, (E,)), 0.0)
    total = jax.random.randint(k[5], (E,), cfg.spawn_total[0], cfg.spawn_total[1] + 1)
    hp = jnp.where(split, jnp.maximum(s.en_max_hp * _uniform(k[6], cfg.split_hp, (E,)), 1.0),
                   _uniform(k[7], cfg.minion_hp, (E,)))
    # A splitter's children count in the reward's scale from the start; spawned ones, like
    # a boss's minions, don't.
    return s._replace(
        en_split=n, en_child_hp=hp, en_spawn_gap=gap, en_spawn_t=gap,
        en_summons=jnp.where(spawner, total, s.en_summons).astype(jnp.int32),
        room_hp=s.room_hp + jnp.sum(n * hp))


def _cycling_spikes(tiles, key, cfg):
    """v1.15: in a share of rooms the spikes retract, together or in a wave.
    -> (tiles, (H, W) int32 even phases)."""
    k = jax.random.split(key, 6)
    cyc = jax.random.uniform(k[0], ()) < cfg.spike_cycle_prob
    more = ((jax.random.uniform(k[1], tiles.shape) < _uniform(k[2], cfg.spike_cycle_density))
            & (tiles == C.FLOOR))
    spiked = cyc & (more | (tiles == C.SPIKES))
    # A flood of spikes could leave no floor to stand on.
    spiked = spiked & (((tiles == C.FLOOR) & ~spiked).sum() > 8)
    rows, cols = jnp.arange(tiles.shape[0])[:, None], jnp.arange(tiles.shape[1])[None, :]
    wave = (jax.random.uniform(k[3], ()) < cfg.spike_wave_prob) * C.SPIKE_WAVE
    along = jnp.where(jax.random.uniform(k[4], ()) < 0.5, rows, cols)
    phase = 2 * jax.random.randint(k[5], (), 0, S.SPIKE_PERIOD) + wave * along
    phase = jnp.broadcast_to(phase % (2 * S.SPIKE_PERIOD), tiles.shape).astype(jnp.int32)
    return jnp.where(spiked, C.SPIKES_CYCLE, tiles), phase


# What a player keeps from one room of a sequence to the next.
_KEPT = ("pl_hearts", "pl_max_hearts", "pl_soul", "pl_iframes", "pl_speed", "pl_fire_delay",
         "pl_shot_speed", "pl_range", "pl_damage", "pl_radius", "pl_active", "pl_active_max",
         "pl_active_charge", "pl_explosive")


def _carry_player(s: State, prev: State, carry, key, cfg) -> State:
    """The player of `prev` in the new room `s` where `carry`: his health and stats, a charge
    more on the active item, now and then some health picked up on the way."""
    k = jax.random.split(key, 2)
    kept = {f: getattr(prev, f) for f in _KEPT}
    found = (jax.random.randint(k[0], (), cfg.seq_heal[0], cfg.seq_heal[1] + 1)
             * (jax.random.uniform(k[1], ()) < cfg.seq_heal_prob))
    kept["pl_hearts"] = jnp.minimum(prev.pl_hearts + found, prev.pl_max_hearts)
    kept["pl_active_charge"] = jnp.minimum(prev.pl_active_charge + 1, prev.pl_active_max)
    kept["rooms_left"] = prev.rooms_left - 1
    return s._replace(**{f: jnp.where(carry, v, getattr(s, f)) for f, v in kept.items()})


def track(s: State) -> State:
    """What an observer sees of each enemy's state over time (bridge/tracks.py, which this
    mirrors): called once per observation, on the state being observed."""
    ghost = C.airborne_ghost(s.en_arch, s.en_hop_left, s.en_ghost)
    atk = C.attacking(s.en_arch, s.en_timer, s.en_telegraph, s.en_guard, s.en_open, s.en_dash,
                      s.en_armed, s.en_gun_t, s.en_move, s.en_trig, s.en_wind, s.en_hold) & ~ghost
    code = (atk * 1 + ghost * 2 + (ghost | s.en_under) * 4
            + ~C.vulnerable(s.en_guard, s.en_open) * 8).astype(jnp.int32)
    same = s.en_code == code
    onset = atk & ~((s.en_code >= 0) & (s.en_code & 1 > 0))
    to = s.pl_pos[None, :] - s.en_pos
    ax, ay, zero = jnp.abs(to[:, 0]), jnp.abs(to[:, 1]), jnp.zeros(C.E_MAX, F32)
    axis = jnp.where((ax >= ay)[:, None], jnp.stack([jnp.sign(to[:, 0]), zero], -1),
                     jnp.stack([zero, jnp.sign(to[:, 1])], -1))
    inward = jnp.array(C.CLING_INWARD, F32)[jnp.maximum(s.en_cling, 0)]
    axis = jnp.where((s.en_cling >= 0)[:, None], inward, axis)
    dist = jnp.linalg.norm(to, axis=-1, keepdims=True)
    line = jnp.where(dist > 1e-3, to / jnp.maximum(dist, 1e-3), 0.0)
    axis = jnp.where((s.en_laser & s.en_shown & ~s.en_lcard)[:, None], line, axis)
    near = ((jnp.linalg.norm(s.lz_pos[None, :, :] - s.en_pos[:, None, :], axis=-1)
             < S.BEAM_START_NEAR) & s.lz_alive[None, :]).any(1)
    turned = _wrap(s.lz_ang - s.lz_seen) / S.DECISION_INTERVAL        # tracks.py BeamTracks
    known = s.lz_alive & (s.lz_seen < C.LASER_UNSEEN)
    return s._replace(
        en_code=jnp.where(s.en_alive, code, -1),
        en_since=jnp.where(same & s.en_alive, s.en_since + S.DECISION_INTERVAL, 0.0),
        en_baxis=jnp.where(onset[:, None], axis, s.en_baxis),
        en_fired=jnp.where(onset, False, s.en_fired) | near,
        lz_rate=jnp.where(known, turned, 0.0),
        lz_seen=jnp.where(s.lz_alive, s.lz_ang, C.LASER_UNSEEN))


def _link_up(s: State, key, cfg) -> State:
    """Segmented enemies: up to two walking non-boss enemies become worm heads and free
    slots their bodies (a chain, each part on a rope to the one ahead); one enemy gets
    invulnerable orbiters. Bodies start inside the head and string out as it moves."""
    E = C.E_MAX
    k = jax.random.split(key, 12)
    idx = jnp.arange(E)
    walker = ((s.en_arch == C.ARCH_CHASER) | (s.en_arch == C.ARCH_WANDERER)) & ~s.en_flying
    ok = (s.en_alive & ~s.en_boss & walker & (s.en_guard == C.GUARD_NONE) & ~s.en_armed
          & ~s.en_trig)
    worm = ok & (jax.random.uniform(k[0], (E,)) < cfg.worm_prob)
    h1 = jnp.argmax(worm)
    has1 = worm.any()
    worm2 = worm & (idx != h1)
    h2 = jnp.argmax(worm2)
    has2 = worm2.any()
    host_ok = (s.en_alive & (s.en_guard != C.GUARD_NEVER) & ~worm & ~s.en_ambush
               & (s.en_cling < 0))
    host = host_ok & (jax.random.uniform(k[1], (E,)) < cfg.orbit_prob)
    h3 = jnp.argmax(host)
    has3 = host.any()
    rint = lambda kk, r: jax.random.randint(kk, (), r[0], r[1] + 1)  # noqa: E731
    k1 = rint(k[2], cfg.worm_segments) * has1
    k2 = rint(k[3], cfg.worm_segments) * has2
    k3 = rint(k[4], cfg.orbiters) * has3

    free = ~s.en_alive
    rank = jnp.where(free, jnp.cumsum(free) - 1, E)
    slot_of = jnp.argsort(rank)                       # slot_of[r] = the free slot of rank r
    prev = slot_of[jnp.clip(rank - 1, 0, E - 1)]
    in1 = free & (rank < k1)
    in2 = free & (rank >= k1) & (rank < k1 + k2)
    in3 = free & (rank >= k1 + k2) & (rank < k1 + k2 + k3)
    parent = jnp.where(in1, jnp.where(rank == 0, h1, prev),
                       jnp.where(in2, jnp.where(rank == k1, h2, prev),
                                 jnp.where(in3, h3, -1))).astype(jnp.int32)
    seg = in1 | in2
    head = jnp.where(in1, h1, jnp.where(in2, h2, h3))
    new = seg | in3
    gap1, gap2 = _uniform(k[5], cfg.worm_gap), _uniform(k[6], cfg.worm_gap)
    gap = jnp.where(in1, gap1, jnp.where(in2, gap2, _uniform(k[7], cfg.orbit_radius)))
    j3 = (rank - k1 - k2).astype(F32)
    orbit = (2 * jnp.pi * j3 / jnp.maximum(k3, 1).astype(F32)
             + jax.random.uniform(k[8], (), F32, 0.0, 2 * jnp.pi))
    ospeed = jnp.where(in3, jnp.deg2rad(_uniform(k[9], cfg.orbit_speed))
                       * jnp.where(jax.random.uniform(k[10], ()) < 0.5, 1.0, -1.0),
                       s.en_speed[head])
    burrow_h = (jax.random.uniform(k[11], (E,)) < cfg.worm_burrow_prob)
    is_head = ((idx == h1) & has1) | ((idx == h2) & has2)
    burrow = is_head & burrow_h
    w = lambda new_v, old: jnp.where(new.reshape((E,) + (1,) * (old.ndim - 1)), new_v, old)  # noqa: E731
    hp = jnp.where(in3, 10.0, s.en_hp[head])
    radius = jnp.where(in3, 10.0, s.en_radius[head])
    s = s._replace(
        en_alive=s.en_alive | new,
        en_arch=w(jnp.where(in3, C.ARCH_FLY, C.ARCH_CHASER).astype(jnp.int32), s.en_arch),
        en_pos=w(s.en_pos[head] + jnp.where(in3[:, None], gap[:, None] * jnp.stack(
            [jnp.cos(orbit), jnp.sin(orbit)], -1), 0.0), s.en_pos),
        en_vel=w(jnp.zeros((E, 2), F32), s.en_vel),
        en_radius=w(radius, s.en_radius), en_hp=w(hp, s.en_hp), en_max_hp=w(hp, s.en_max_hp),
        en_speed=w(jnp.zeros(E, F32), s.en_speed), en_flying=w(in3, s.en_flying),
        en_timer=w(jnp.full(E, 1000.0, F32), s.en_timer),
        en_hop_left=w(jnp.zeros(E, F32), s.en_hop_left), en_ghost=w(jnp.zeros(E, bool), s.en_ghost),
        en_boss=w(jnp.zeros(E, bool), s.en_boss), en_champion=w(jnp.zeros(E, bool), s.en_champion),
        en_armed=w(jnp.zeros(E, bool), s.en_armed),
        en_guard=w(jnp.where(in3, C.GUARD_NEVER, C.GUARD_NONE).astype(jnp.int32), s.en_guard),
        en_open=w(jnp.zeros(E, bool), s.en_open), en_dash=w(jnp.zeros(E, F32), s.en_dash),
        en_creep=w(jnp.full(E, -1, jnp.int32), s.en_creep),
        en_moves=w(jnp.zeros(E, jnp.int32), s.en_moves),
        en_move=w(jnp.full(E, C.MOVE_BASE, jnp.int32), s.en_move),
        en_summons=w(jnp.zeros(E, jnp.int32), s.en_summons),
        en_laser=w(jnp.zeros(E, bool), s.en_laser), en_bomber=w(jnp.zeros(E, bool), s.en_bomber),
        en_explode=w(jnp.zeros(E, bool), s.en_explode), en_lob=w(jnp.zeros(E, bool), s.en_lob),
        en_parent=w(parent, s.en_parent),
        en_link=w(jnp.where(seg, C.LINK_SEGMENT, C.LINK_ORBIT).astype(jnp.int32), s.en_link),
        en_gap=w(gap, s.en_gap), en_orbit=w(orbit, s.en_orbit), en_ospeed=w(ospeed, s.en_ospeed),
        en_burrow=s.en_burrow | burrow,
        en_aimed=w(jnp.zeros(E, bool), s.en_aimed), en_ambush=w(jnp.zeros(E, bool), s.en_ambush),
        en_proc=w(jnp.zeros(E, bool), s.en_proc),
        en_trig=w(jnp.zeros(E, bool), s.en_trig), en_wind=w(jnp.zeros(E, F32), s.en_wind),
        en_hold=w(jnp.zeros(E, F32), s.en_hold), en_cling=w(jnp.full(E, -1, jnp.int32), s.en_cling),
        en_crawl=w(jnp.zeros(E, bool), s.en_crawl),
        en_patrol=w(jnp.full(E, -1, jnp.int32), s.en_patrol),
        en_btimer=jnp.where(burrow, _uniform(jax.random.fold_in(key, 1), cfg.burrow_up, (E,)),
                            s.en_btimer),
    )
    counts = s.en_alive & (s.en_guard != C.GUARD_NEVER)
    return s._replace(room_hp=jnp.sum(jnp.where(counts, s.en_hp, 0.0)))


def _links(s: State, pos0, key, cfg) -> State:
    """One update of the segmented enemies, after everyone else moved: worm heads dive
    and surface; each body part is pulled to within its rope length of the part ahead
    (from where it stood, ignoring its own archetype's step); orbiters circle their host.
    A part whose parent died is free: a worm part becomes a head, an orbiter dies."""
    E = C.E_MAX
    par = jnp.clip(s.en_parent, 0, E - 1)
    attached = s.en_alive & (s.en_parent >= 0) & s.en_alive[par]
    seg = attached & (s.en_link == C.LINK_SEGMENT)
    orb = attached & (s.en_link == C.LINK_ORBIT)
    loose_seg = s.en_alive & (s.en_link == C.LINK_SEGMENT) & ~attached
    loose_orb = s.en_alive & (s.en_link == C.LINK_ORBIT) & ~attached
    # Burrowing heads.
    heads = s.en_alive & s.en_burrow
    bt = jnp.where(heads, s.en_btimer - 1.0, s.en_btimer)
    flip = heads & (bt <= 0)
    under = jnp.where(flip, ~s.en_under, s.en_under)
    k = jax.random.split(key, 2)
    bt = jnp.where(flip, jnp.where(under, _uniform(k[0], cfg.burrow_down, (E,)),
                                   _uniform(k[1], cfg.burrow_up, (E,))), bt)
    pos = jnp.where(seg[:, None], pos0, s.en_pos)
    for _ in range(C.SEG_MAX):                         # a chain settles one link per pass
        pp = pos[par]
        v = pos - pp
        d = jnp.linalg.norm(v, axis=-1)
        pulled = pp + v * (s.en_gap / jnp.maximum(d, 1e-3))[:, None]
        pos = jnp.where((seg & (d > s.en_gap))[:, None], pulled, pos)
        under = jnp.where(seg, under[par], under)
    ang = jnp.where(orb, s.en_orbit + s.en_ospeed, s.en_orbit)
    ring = pos[par] + s.en_gap[:, None] * jnp.stack([jnp.cos(ang), jnp.sin(ang)], -1)
    pos = jnp.where(orb[:, None], ring, pos)
    moved = seg | orb
    return s._replace(
        en_pos=pos,
        en_vel=jnp.where(moved[:, None], pos - jnp.where(seg[:, None], pos0, s.en_pos), s.en_vel),
        en_orbit=ang, en_under=under & s.en_alive, en_btimer=bt,
        en_alive=s.en_alive & ~loose_orb,
        en_link=jnp.where(loose_seg, C.LINK_NONE, s.en_link),
        en_parent=jnp.where(loose_seg | loose_orb, -1, s.en_parent),
        en_speed=jnp.where(loose_seg, s.en_ospeed, s.en_speed),
    )


def path_hint(s: State):
    """(schema v7 path features (4,), path length in tiles) for the player (bridge/pathing.py)."""
    walk, _, _ = R.solid_masks(s.tiles)
    h, w = s.tiles.shape
    c, r = R.tile_of(s.en_pos)
    src = jnp.zeros((h, w), jnp.int32).at[jnp.clip(r, 0, h - 1), jnp.clip(c, 0, w - 1)].max(
        s.en_alive.astype(jnp.int32)) > 0
    pc, pr = R.tile_of(s.pl_pos)
    dx, dy, dist, ok = pathing.hint(jnp, ~walk, src, jnp.clip(pc, 0, w - 1),
                                    jnp.clip(pr, 0, h - 1), loop=jax.lax.fori_loop)
    return jnp.stack(pathing.features(jnp, dx, dy, dist, ok)).astype(F32), dist


# --------------------------------------------------------------------------- one game update

def _on_creep(s: State) -> jax.Array:
    """(C,) creep blobs the player stands on (center within radius + half the hitbox)."""
    d = jnp.linalg.norm(s.cr_pos - s.pl_pos, axis=-1)
    return s.cr_alive & (d < s.cr_radius + s.pl_radius * 0.5)


def _player_move(s: State, move, walk):
    u = _MOVE_UNIT[move]
    on = _on_creep(s)
    slow = (on & (s.cr_kind == C.CREEP_SLOW)).any()
    slip = (on & (s.cr_kind == C.CREEP_SLIP)).any()
    # Slippery: less friction, with the push scaled so the top speed stays the same.
    friction = jnp.where(slip, C.SLIP_FRICTION, C.PLAYER_FRICTION)
    accel = (C.PLAYER_MAX_RAW_VEL_PER_SPEED * s.pl_speed * (1 - friction)
             / C.PLAYER_RAW_PER_WORLD) * jnp.where(slow, s.creep_slow, 1.0)
    vel = s.pl_vel * friction + u * accel
    pos, blocked = R.move_box(s.pl_pos, vel, s.pl_radius, walk)
    return s._replace(pl_pos=pos, pl_vel=jnp.where(blocked, 0.0, vel))


def _player_fire(s: State, shoot, cfg):
    fire = (shoot > 0) & (s.pl_fire_cd <= 0)
    d = _SHOOT_UNIT[shoot]
    # Aimless: no enemy near the tear's lane (ahead within range + 2 tiles, close to the side).
    rel = s.en_pos - s.pl_pos
    along = rel @ d
    side = jnp.abs(rel[:, 0] * d[1] - rel[:, 1] * d[0])
    lane = (s.en_alive & (along > -s.en_radius) & (along < s.pl_range + 2 * C.TILE)
            & (side < s.en_radius + C.TEAR_RADIUS + cfg.aim_lane_slack))
    aimless = fire & ~lane.any()
    p_raw = s.pl_vel * C.PLAYER_RAW_PER_WORLD
    par = jnp.dot(p_raw, d)
    perp = p_raw - par * d
    vel = (d * (C.TEAR_SPEED_PER_SHOT_SPEED * s.pl_shot_speed + C.TEAR_INHERIT_PARALLEL * par)
           + C.TEAR_INHERIT_PERP * perp) / C.OTHER_RAW_PER_WORLD
    free = ~s.te_alive
    put = (jnp.arange(C.T_MAX) == jnp.argmax(free)) & fire & free.any()
    life = s.pl_range / (C.TEAR_SPEED_PER_SHOT_SPEED * s.pl_shot_speed)
    return s._replace(
        te_alive=s.te_alive | put,
        te_pos=jnp.where(put[:, None], s.pl_pos, s.te_pos),
        te_vel=jnp.where(put[:, None], vel, s.te_vel),
        te_life=jnp.where(put, life, s.te_life),
        te_damage=jnp.where(put, s.pl_damage, s.te_damage),
        pl_fire_cd=jnp.where(fire, s.pl_fire_delay, s.pl_fire_cd - 1.0),
    ), aimless


def _tears(s: State, shot_solid, cfg):
    pos = s.te_pos + s.te_vel
    life = s.te_life - 1.0
    c, r = R.tile_of(pos)
    blocked = R.solid_at(shot_solid, c, r)
    alive = s.te_alive & (life > 0) & ~blocked
    # Tears that stop on poop or a fireplace damage it: poop counts hits, fires lose HP.
    h, w = s.tiles.shape
    rc, cc = jnp.clip(r, 0, h - 1), jnp.clip(c, 0, w - 1)
    code = s.tiles[rc, cc]
    breaks = s.te_alive & blocked & ((code == C.POOP) | (code == C.FIRE))
    dmg = jnp.where(code == C.POOP, 1.0, s.te_damage) * breaks
    tile_hp = s.tile_hp.at[rc, cc].add(-dmg)
    gone = ((s.tiles == C.POOP) | (s.tiles == C.FIRE)) & (tile_hp <= 0)
    s = s._replace(tiles=jnp.where(gone, C.FLOOR, s.tiles),
                   tile_hp=jnp.where(gone, 0.0, tile_hp))
    d = jnp.linalg.norm(pos[:, None, :] - s.en_pos[None, :, :], axis=-1)
    hit = (alive[:, None] & (s.en_alive & _tangible(s))[None, :]
           & (d < C.TEAR_RADIUS + s.en_radius[None, :]))
    any_hit = hit.any(1)
    target = jax.nn.one_hot(jnp.argmax(hit, 1), C.E_MAX) * any_hit[:, None]
    # Guarded enemies absorb tears without damage.
    vuln = C.vulnerable(s.en_guard, s.en_open)
    dmg = (target * s.te_damage[:, None]).sum(0) * vuln
    wasted = (target * ~vuln[None, :]).sum()
    if cfg.guard_tear_hold > 0:                      # a closed Host stays shut under fire
        shut = (s.en_guard == C.GUARD_NEAR) & ~s.en_open & (target.sum(0) > 0)
        s = s._replace(en_gtimer=jnp.where(
            shut, jnp.maximum(s.en_gtimer, cfg.guard_tear_hold), s.en_gtimer))
    dealt = jnp.minimum(dmg, jnp.maximum(s.en_hp, 0.0)) * s.en_alive
    hp = s.en_hp - dmg
    # Explosive tears go off where they end.
    ended = s.te_alive & ~(alive & ~any_hit)
    near = jnp.linalg.norm(pos - s.pl_pos, axis=-1) < C.BOMB_RADIUS
    boom = s.pl_explosive & (ended & near).any()
    return s._replace(te_pos=pos, te_life=life, te_alive=alive & ~any_hit,
                      en_hp=hp, en_alive=s.en_alive & (hp > 0)), dealt.sum(), wasted, boom


def _tangible(s: State) -> jax.Array:
    """Enemies that tears and the player can touch (airborne ghost hoppers can't)."""
    return ~C.airborne_ghost(s.en_arch, s.en_hop_left, s.en_ghost) & ~s.en_under


def engageable(s: State, tear_hold: float = 0.0) -> jax.Array:
    """() bool: is there an enemy he could hurt now, or a Host-like one that would open if he
    walked up to it? False while all are behind timed guards, underground, in the air or
    (Hosts) in the pause after closing. A Host his own tears keep shut (at most `tear_hold`
    updates more) counts: shooting at it mustn't stop the standoff clock."""
    waits = (s.en_guard == C.GUARD_NEAR) & ~s.en_open & (s.en_gtimer <= tear_hold)
    return (s.en_alive & _tangible(s) & (C.vulnerable(s.en_guard, s.en_open) | waits)).any()


def _guards(s: State, dist):
    """Advance TIMED / NEAR guards one update. Returns (open, timer, just_opened)."""
    g, was_open = s.en_guard, s.en_open
    gt = s.en_gtimer - 1.0
    timed = s.en_alive & (g == C.GUARD_TIMED)
    flip = timed & (gt <= 0)
    open_ = jnp.where(flip, ~was_open, was_open)
    gt = jnp.where(flip, jnp.where(open_, s.en_gopen, s.en_gclosed), gt)
    near = s.en_alive & (g == C.GUARD_NEAR)
    close = near & was_open & (gt <= 0)
    opening = near & ~was_open & (gt <= 0) & (dist < s.en_gtrigger)
    open_ = jnp.where(close, False, jnp.where(opening, True, open_))
    gt = jnp.where(close, s.en_gclosed, jnp.where(opening, s.en_gopen, gt))
    gt = jnp.where(near & ~open_, jnp.maximum(gt, 0.0), gt)    # closed: waits for the player
    return open_, gt, (open_ & ~was_open)


def _enemies(s: State, key, walk, fly, cfg, field):
    k_fly, k_aim, k_proj, k_dir, k_turn = jax.random.split(key, 5)
    to_p = s.pl_pos[None, :] - s.en_pos
    dist = jnp.linalg.norm(to_p, axis=-1, keepdims=True)
    g_open, g_timer, g_opened = _guards(s, dist[:, 0])
    guarded = (s.en_guard == C.GUARD_TIMED) | (s.en_guard == C.GUARD_NEAR)
    g_closed = guarded & ~g_open
    dirp = to_p / jnp.maximum(dist, 1e-3)
    sp = s.en_speed[:, None]
    aim = s.pl_pos[None, :] + jax.random.normal(k_aim, s.en_pos.shape, F32) * s.en_aim_err[:, None]
    jump = aim - s.en_pos
    jump_len = jnp.linalg.norm(jump, axis=-1, keepdims=True)
    jump = jump * jnp.minimum(1.0, s.en_hop_range[:, None] / jnp.maximum(jump_len, 1e-3))

    # Boss moves: a base stretch of archetype behavior, then a windup, then the move.
    # `busy` bosses skip their archetype's moving and shooting this update.
    km = jax.random.split(jax.random.fold_in(key, 13), 6)
    boss = s.en_alive & (s.en_moves > 0)
    mt = s.en_mtimer - 1.0
    move = s.en_move
    pick = (boss & (move == C.MOVE_BASE) & (mt <= 0) & (s.en_hop_left <= 0)
            & (s.en_dash <= 0))
    bits = ((s.en_moves[:, None] >> jnp.arange(len(C.BOSS_MOVES))) & 1) > 0
    choice = jnp.array(C.BOSS_MOVES)[jax.random.categorical(km[0], jnp.where(bits, 0.0, -1e9))]
    move = jnp.where(pick, C.MOVE_WINDUP, move)
    mnext = jnp.where(pick, choice, s.en_mnext)
    mt = jnp.where(pick, s.en_telegraph, mt)
    go = boss & (move == C.MOVE_WINDUP) & (mt <= 0)
    slam0, dash0 = go & (mnext == C.MOVE_SLAM), go & (mnext == C.MOVE_DASH)
    burst0, summon = go & (mnext == C.MOVE_BURST), go & (mnext == C.MOVE_SUMMON)
    laser0 = go & (mnext == C.MOVE_LASER)
    stomp0 = go & (mnext == C.MOVE_STOMP)
    move = jnp.where(slam0, C.MOVE_SLAM, jnp.where(dash0, C.MOVE_DASH, jnp.where(
        burst0, C.MOVE_BURST, jnp.where(laser0, C.MOVE_LASER, jnp.where(
            stomp0, C.MOVE_STOMP, jnp.where(summon, C.MOVE_BASE, move))))))
    base_t = _uniform(km[1], cfg.boss_base_time, mt.shape)
    l_time = _uniform(jax.random.fold_in(key, 17), cfg.laser_time, mt.shape)
    none = jnp.zeros(mt.shape, bool)
    l_follow, b_spin, t_spin, spin_life = none, none, none, l_time
    if _beams_turn(cfg):                      # v1.21: which attacks starting now turn
        kb = jax.random.split(jax.random.fold_in(key, 61), 5)
        does = jax.random.categorical(kb[0], jnp.log(jnp.array(cfg.boss_beam_probs, F32)),
                                      shape=mt.shape)
        b_spin = laser0 & (does == C.BEAM_SPIN)
        l_follow = jnp.where(laser0, does == C.BEAM_FOLLOW, ~s.en_lcard & (
            jax.random.uniform(kb[1], mt.shape) < cfg.beam_follow_prob))
        t_spin = (s.en_beams > 1) & (jax.random.uniform(kb[2], mt.shape) < cfg.beam_spin_prob)
        spin_life = _uniform(kb[3], cfg.beam_spin_life, mt.shape)
        l_time = jnp.where(b_spin, spin_life, jnp.where(
            l_follow, _uniform(kb[4], cfg.beam_follow_life, mt.shape), l_time))
    mt = jnp.where(summon, base_t, jnp.where(burst0, 0.0, jnp.where(laser0, l_time, mt)))
    mt = jnp.where(stomp0, _uniform(jax.random.fold_in(key, 22), cfg.stomp_shadow, mt.shape), mt)
    under0 = s.en_under | stomp0
    mcount = jnp.where(burst0, jax.random.randint(
        km[2], mt.shape, cfg.boss_burst_volleys[0], cfg.boss_burst_volleys[1] + 1).astype(F32),
        s.en_mcount)
    hop_left0 = jnp.where(slam0, s.en_hop_dur, s.en_hop_left)
    dash_in = jnp.where(dash0, _uniform(km[3], cfg.boss_dash_time, mt.shape), s.en_dash)
    dir_in = jnp.where(dash0[:, None], dirp, s.en_dir)
    busy = boss & (move != C.MOVE_BASE)

    # Chasers walk the walking-distance field (around rocks, pits and an L's corner);
    # in open floor that is straight at the player.
    walk_dir = jax.vmap(R.field_dir, in_axes=(None, 0, None))(field, s.en_pos, s.pl_pos)
    chase_v = s.en_vel * (1 - C.CHASER_SMOOTH) + walk_dir * sp * C.CHASER_SMOOTH
    jit = jax.random.normal(k_fly, s.en_vel.shape, F32) * sp * C.FLY_JITTER
    fly_v = s.en_vel * (1 - C.FLY_SMOOTH) + (dirp * sp + jit) * C.FLY_SMOOTH
    arch = s.en_arch[:, None]
    vel = jnp.where(arch == C.ARCH_FLY, fly_v,
                    jnp.where(arch == C.ARCH_CHASER, chase_v, 0.0))

    # Hoppers rest on the ground for `period` updates, then hop for `hop_dur` updates at
    # a constant velocity toward a spot near the player (at most `hop_range` away).
    hopper = s.en_alive & (s.en_arch == C.ARCH_HOPPER) & ~busy
    grounded = hop_left0 <= 0
    timer = jnp.where(hopper & grounded, s.en_timer - 1.0, s.en_timer)
    start = hopper & grounded & (timer <= 0)
    hop_left = jnp.where(start, s.en_hop_dur, hop_left0)
    hop_v = jnp.where((start | slam0)[:, None], jump / s.en_hop_dur[:, None], s.en_vel)
    vel = jnp.where((arch == C.ARCH_HOPPER), jnp.where(hop_left[:, None] > 0, hop_v, 0.0), vel)

    # Chargers: wander along an axis (turning on a timer or at a wall); when rested and
    # the player is lined up on an axis within range, charge that way until a wall.
    charger = s.en_alive & (s.en_arch == C.ARCH_CHARGER) & ~busy
    axis_walker = charger | (s.en_alive & (s.en_arch == C.ARCH_WANDERER) & ~busy)
    ax, ay = jnp.abs(to_p[:, 0]), jnp.abs(to_p[:, 1])
    line_h, line_v = ay < s.en_align, ax < s.en_align
    # v1.12 ambushers underground (`hidden`) chase the player unseen and surface once
    # within `en_gap` of it (or after waiting too long), then stand still for a windup.
    amb = charger & s.en_ambush
    hidden = amb & under0
    bt_a = jnp.where(amb, s.en_btimer - 1.0, s.en_btimer)
    emerge = hidden & (bt_a <= 0) & ((dist[:, 0] < s.en_gap) | (bt_a <= -cfg.ambush_wait))
    ka = jax.random.split(jax.random.fold_in(key, 25), 5)
    timer = jnp.where(emerge, _uniform(ka[0], cfg.ambush_windup, timer.shape), timer)
    bt_a = jnp.where(emerge, _uniform(ka[1], cfg.ambush_up, timer.shape), bt_a)
    hidden = hidden & ~emerge
    aimed = charger & s.en_aimed & ~hidden
    go_c = (charger & ~hidden & (dash_in <= 0) & (timer <= 0)
            & ((line_h | line_v) | aimed) & (dist[:, 0] < s.en_charge_range))
    horiz = line_h & (~line_v | (ax >= ay))
    zero = jnp.zeros_like(ax)
    cdir = jnp.where(horiz[:, None], jnp.stack([jnp.sign(to_p[:, 0]), zero], -1),
                     jnp.stack([zero, jnp.sign(to_p[:, 1])], -1))
    # Aimed dashes: at the player, a few degrees to ~30 off, for `dash_time` updates.
    err = jnp.deg2rad(cfg.dash_aim_error) * jax.random.normal(ka[2], ax.shape, F32)
    ce, se = jnp.cos(err), jnp.sin(err)
    adir = jnp.stack([dirp[:, 0] * ce - dirp[:, 1] * se, dirp[:, 0] * se + dirp[:, 1] * ce], -1)
    cdir = jnp.where(aimed[:, None], adir, cdir)
    dash = jnp.where(go_c, jnp.where(aimed, _uniform(ka[3], cfg.dash_time, ax.shape),
                                     float(C.CHARGE_MAX)), dash_in)
    turn = jnp.where(axis_walker, s.en_turn - 1.0, s.en_turn)
    retarget = axis_walker & (dash <= 0) & (turn <= 0)
    rdir = jnp.array(C.CARDINALS, F32)[jax.random.randint(k_dir, turn.shape, 0, 4)]
    cdir = jnp.where(go_c[:, None], cdir, jnp.where(retarget[:, None], rdir, dir_in))
    turn = jnp.where(retarget, _uniform(k_turn, cfg.wander_turn, turn.shape), turn)
    c_speed = jnp.where(dash > 0, s.en_charge_speed, s.en_speed)
    vel = jnp.where(axis_walker[:, None], cdir * c_speed[:, None], vel)
    # Ambushers: underground they walk the field toward the player; up, they stand still
    # between dashes.
    vel = jnp.where(hidden[:, None], walk_dir * sp,
                    jnp.where((amb & (dash <= 0))[:, None], 0.0, vel))

    # Busy bosses: still while winding up or bursting, flying at the landing spot in a
    # slam, straight at where the player was in a dash.
    slamming = busy & (move == C.MOVE_SLAM)
    b_dashing = busy & (move == C.MOVE_DASH)
    # Stomping: a shadow (intangible, at floor height) tracks the player, holds still
    # for the last `stomp_lock` updates, then lands where it is.
    stomping = busy & (move == C.MOVE_STOMP)
    shadow = stomping & under0
    track = dirp * jnp.minimum(cfg.stomp_speed, dist)
    s_vel = jnp.where((shadow & (mt > cfg.stomp_lock))[:, None], track, 0.0)
    b_vel = jnp.where(slamming[:, None], hop_v,
                      jnp.where(b_dashing[:, None], cdir * s.en_charge_speed[:, None],
                                jnp.where(stomping[:, None], s_vel, 0.0)))
    vel = jnp.where(busy[:, None], b_vel, vel)

    # v1.14 triggered emitters: once rested and lined up with the player, fix the axis and
    # charge standing still, then attack along it, and stand while the beam lasts.
    # Wall-clingers measure alignment along their wall and always attack straight inward.
    trig = s.en_alive & s.en_trig
    cling = s.en_alive & (s.en_cling >= 0)
    top_bottom = s.en_cling <= C.CLING_BOTTOM
    inward = jnp.array(C.CLING_INWARD, F32)[jnp.maximum(s.en_cling, 0)]
    k_t = jax.random.split(jax.random.fold_in(key, 41), 4)
    offline = jnp.where(cling, jnp.where(top_bottom, ax, ay), jnp.minimum(ax, ay))
    nearest = jnp.where((ax >= ay)[:, None], jnp.stack([jnp.sign(to_p[:, 0]), zero], -1),
                        jnp.stack([zero, jnp.sign(to_p[:, 1])], -1))
    hold = jnp.maximum(s.en_hold - 1.0, 0.0)
    ready = trig & (s.en_wind <= 0) & (hold <= 0)
    timer = jnp.where(ready, timer - 1.0, timer)
    begin = ready & (timer <= 0) & (offline < s.en_align)
    tdir = jnp.where(begin[:, None], jnp.where(cling[:, None], inward, nearest), s.en_tdir)
    wind = jnp.where(begin, s.en_wdur, s.en_wind)
    charging = trig & (wind > 0)
    wind = jnp.where(charging, wind - 1.0, wind)
    release = charging & (wind <= 0)
    t_beam = release & (s.en_beams > 0)
    t_life = jnp.where(t_spin, spin_life, _uniform(k_t[0], cfg.laser_time))
    hold = jnp.where(t_beam, t_life, hold)
    timer = jnp.where(release, s.en_period, timer)
    vel = jnp.where((trig & (charging | (hold > 0)))[:, None], 0.0, vel)
    vel = jnp.where((s.en_locked & s.en_laser)[:, None], 0.0, vel)     # v1.20
    # Clingers slide along their wall: trackers toward the player's spot, crawlers at random.
    c_turn = cling & s.en_crawl & (s.en_turn <= 0)
    c_sign = jnp.where(c_turn, jnp.where(jax.random.uniform(k_t[1], ax.shape) < 0.5, 1.0, -1.0),
                       jnp.where(s.en_dir.sum(-1) >= 0, 1.0, -1.0))
    turn = jnp.where(cling, jnp.where(c_turn, _uniform(k_t[2], cfg.wander_turn, ax.shape),
                                      s.en_turn - 1.0), turn)
    to_a = jnp.where(top_bottom, to_p[:, 0], to_p[:, 1])
    slide = jnp.where(s.en_crawl, c_sign * s.en_speed, jnp.clip(to_a, -s.en_speed, s.en_speed))
    slide = jnp.where(charging | (hold > 0), 0.0, slide)
    along = jnp.where(top_bottom[:, None], jnp.array([1.0, 0.0], F32), jnp.array([0.0, 1.0], F32))
    vel = jnp.where(cling[:, None], along * slide[:, None], vel)
    cdir = jnp.where(cling[:, None], along * c_sign[:, None], cdir)
    # v1.21 patrols: toward their wall and along it, turning back in the corners, also while
    # shooting; not in the moves that go somewhere, nor while a laser charges or lasts.
    pat = s.en_alive & (s.en_patrol >= 0) & (
        (move == C.MOVE_BASE) | (move == C.MOVE_BURST) | ((move == C.MOVE_WINDUP) & (
            (mnext == C.MOVE_BURST) | (mnext == C.MOVE_SUMMON))))
    p_tb = s.en_patrol <= C.CLING_BOTTOM
    p_along = jnp.where(p_tb[:, None], jnp.array([1.0, 0.0], F32), jnp.array([0.0, 1.0], F32))
    p_out = -jnp.array(C.CLING_INWARD, F32)[jnp.maximum(s.en_patrol, 0)]
    p_sign = jnp.where((s.en_dir * p_along).sum(-1) >= 0, 1.0, -1.0)
    vel = jnp.where(pat[:, None], (p_along * p_sign[:, None] + p_out) * sp, vel)
    vel = jnp.where(s.en_alive[:, None], vel, 0.0)

    # Slamming bosses fly over everything, like flyers.
    solid = jnp.where((s.en_flying | slamming | shadow)[:, None, None], fly[None], walk[None])
    pos, blocked = jax.vmap(R.move_box)(s.en_pos, vel, s.en_radius, solid)
    p_back = jnp.where(jnp.where(p_tb, blocked[:, 0], blocked[:, 1]), -p_sign, p_sign)
    cdir = jnp.where(pat[:, None], p_along * p_back[:, None], cdir)
    # Clingers sit half in the wall, so they skip the box collision and stop at the corners.
    ca = jnp.where(top_bottom, s.en_pos[:, 0], s.en_pos[:, 1]) + slide
    last = jnp.where(top_bottom, (~fly).any(0).sum(), (~fly).any(1).sum()).astype(F32) * C.TILE
    ca1 = jnp.clip(ca, C.TILE, last)
    turn = jnp.where(cling & (ca != ca1), 0.0, turn)
    c_pos = jnp.where(top_bottom[:, None], jnp.stack([ca1, s.en_pos[:, 1]], -1),
                      jnp.stack([s.en_pos[:, 0], ca1], -1))
    pos = jnp.where(cling[:, None], c_pos, pos)
    vel = jnp.where(blocked & ~cling[:, None], 0.0, vel)
    vel = jnp.where(cling[:, None], pos - s.en_pos, vel)

    hit_wall = axis_walker & blocked.any(-1)
    dashing = charger & (dash > 0)
    timer = jnp.where(charger & ~dashing, timer - 1.0, timer)
    dash = jnp.where(dashing | b_dashing, dash - 1.0, dash)
    ended = dashing & ((dash <= 0) | hit_wall)
    b_ended = b_dashing & ((dash <= 0) | blocked.any(-1))
    dash = jnp.where(ended | b_ended, 0.0, dash)
    timer = jnp.where(ended, s.en_period, timer)
    turn = jnp.where(axis_walker & ~dashing & hit_wall, 0.0, turn)   # walked into a wall: turn
    # Ambushers dive again when their time up is over and they aren't dashing.
    dive = amb & ~hidden & ~emerge & (bt_a <= 0) & (dash <= 0)
    bt_a = jnp.where(dive, _uniform(ka[4], cfg.ambush_hidden, timer.shape), bt_a)
    gap_a = jnp.where(dive, _uniform(jax.random.fold_in(key, 26), cfg.ambush_emerge,
                                     timer.shape), s.en_gap)

    in_air = (hopper | slamming) & (hop_left > 0)
    new_left = jnp.where(in_air, hop_left - 1.0, hop_left)
    landed = in_air & (new_left <= 0)
    slam_landed = landed & slamming
    landed = landed & hopper
    timer = jnp.where(landed, s.en_period, timer)
    new_left = jnp.maximum(new_left, 0.0)

    # Shooters: count down, show `attacking` for the last `telegraph` updates, fire at 0.
    # A closed guard holds the count; a Host-like guard fires soon after it opens.
    shooter = s.en_alive & (s.en_arch == C.ARCH_SHOOTER) & ~busy & ~s.en_trig
    timer = jnp.where(shooter & g_opened & (s.en_guard == C.GUARD_NEAR),
                      jnp.minimum(timer, s.en_telegraph), timer)
    timer = jnp.where(shooter & ~g_closed, timer - 1.0, timer)
    fire = shooter & ~g_closed & (timer <= 0)
    timer = jnp.where(fire, s.en_period, timer)
    # Armed movers: walkers, flyers and chargers on their own gun timer (charging or not);
    # armed hoppers when they land.
    armed = s.en_alive & s.en_armed
    gunner = armed & ~hopper & ~busy & (s.en_arch != C.ARCH_HOPPER) & ~hidden
    gun_t = jnp.where(gunner & ~g_closed, s.en_gun_t - 1.0, s.en_gun_t)
    gun_fire = gunner & ~g_closed & (gun_t <= 0)
    gun_t = jnp.where(gun_fire, s.en_gun_period, gun_t)
    fire = fire | gun_fire | (armed & hopper & landed & ~g_closed)

    # Burst volleys every `boss_burst_gap` updates; armed bosses land a slam with a ring.
    bursting = busy & (move == C.MOVE_BURST)
    b_fire = bursting & (mt <= 0)
    mcount = jnp.where(b_fire, mcount - 1.0, mcount)
    mt = jnp.where(b_fire, _uniform(km[4], cfg.boss_burst_gap, mt.shape), mt)
    shoots = armed | (s.en_arch == C.ARCH_SHOOTER)
    ring_fire = slam_landed & shoots
    lasering = busy & (move == C.MOVE_LASER) & ~laser0
    land = shadow & ~stomp0 & (mt <= 0)
    stomped = stomping & ~under0 & (mt <= 0)
    mt = jnp.where(land, _uniform(jax.random.fold_in(key, 23), cfg.stomp_land, mt.shape), mt)
    under = jnp.where(land | emerge, False, jnp.where(dive, True, under0))
    done = ((b_fire & (mcount <= 0)) | slam_landed | b_ended | (lasering & (mt <= 0))
            | stomped)
    move = jnp.where(done, C.MOVE_BASE, move)
    mt = jnp.where(done, base_t, mt)
    vel = jnp.where((slam_landed | b_ended)[:, None], 0.0, vel)   # no slide after a landing

    # v1.20: a laser's line is fixed when its charge starts (`attacking`), not when it fires.
    lock_ang = jnp.where(s.en_locked, jnp.degrees(jnp.arctan2(s.en_tdir[:, 1], s.en_tdir[:, 0])),
                         jnp.nan)                          # nan: aim now
    locked = s.en_locked
    if cfg.laser_lock:
        tel = s.en_telegraph
        locked = ((s.en_laser & ~g_closed
                   & ((shooter & (timer <= tel)) | (gunner & (gun_t <= tel))))
                  | (boss & (move == C.MOVE_WINDUP) & (mnext == C.MOVE_LASER)))
        fix = locked & (~s.en_locked | fire)
        ahead = jnp.where((s.en_lcard)[:, None], nearest, dirp)
        tdir = jnp.where(fix[:, None], ahead, tdir)

    s = s._replace(en_pos=pos, en_vel=vel, en_timer=timer, en_hop_left=new_left, en_gun_t=gun_t,
                   en_locked=locked,
                   en_open=g_open, en_gtimer=g_timer, en_dir=cdir, en_dash=dash, en_turn=turn,
                   en_move=move, en_mnext=mnext, en_mtimer=mt, en_mcount=mcount, en_under=under,
                   en_btimer=bt_a, en_gap=gap_a, en_wind=wind, en_hold=hold, en_tdir=tdir)
    # Laser and bomber enemies fire a laser / drop a troll bomb instead of their shots.
    t_shot = release & (s.en_beams == 0)
    shots = (fire & ~s.en_laser & ~s.en_bomber) | b_fire | ring_fire | t_shot
    aim_dir = jnp.where(trig[:, None], tdir, dirp)
    s = _spawn_projectiles(s, shots, aim_dir, k_proj, cfg, force_ring=ring_fire)
    s = _spawn_beams(s, t_beam, b_spin, t_spin, jnp.where(b_spin, spin_life, t_life),
                     jax.random.fold_in(key, 62), cfg, fly)
    s = _spawn_laser(s, (fire & s.en_laser) | (laser0 & ~b_spin), lock_ang, l_follow, l_time,
                     jax.random.fold_in(key, 18), cfg, fly)
    s = _spawn_bomb(s, fire & s.en_bomber, jax.random.fold_in(key, 19), cfg, walk)
    return _summon(s, summon, km[5], cfg)


def _beam_length(start, ang, fly):
    """How far a laser from `start` (2,) at `ang` degrees reaches: to the wall, over rocks
    and pits."""
    rad = jnp.deg2rad(ang)
    d = jnp.stack([jnp.cos(rad), jnp.sin(rad)])
    t = jnp.arange(C.LASER_RAY_N, dtype=F32) * C.LASER_RAY_STEP
    c, r = R.tile_of(start[None, :] + t[:, None] * d[None, :])
    stop = R.solid_at(fly, c, r)
    return t[jnp.where(stop.any(), jnp.argmax(stop), C.LASER_RAY_N - 1)] + C.LASER_OVERSHOOT


def _spawn_beams(s: State, fire, cross, spin, life, key, cfg, fly) -> State:
    """v1.14: the first releasing emitter's 1, 2 (forward and back) or 4 beams along its
    fixed axis, into free slots. v1.21: or the `cross` of four of a boss, on the axes or the
    diagonals. A boss's cross, and an emitter's beams if it is one that does (`spin`), start
    to turn after a moment, all the same way."""
    fire = fire | cross
    who = jnp.argmax(fire)
    free = ~s.lz_alive
    rank = jnp.cumsum(free) - 1
    put = free & (rank < jnp.where(cross[who], 4, s.en_beams[who])) & fire.any()
    base = jnp.degrees(jnp.arctan2(s.en_tdir[who, 1], s.en_tdir[who, 0]))
    k = jax.random.split(key, 4)
    base = jnp.where(cross[who], 45.0 * jax.random.bernoulli(k[0]), base)
    spins = cross[who] | spin[who]
    turn = _uniform(k[1], cfg.beam_spin_turn) * jnp.where(jax.random.bernoulli(k[2]), 1.0, -1.0)
    dmg = jnp.where(s.en_boss[who], cfg.laser_damage_boss, 1).astype(jnp.int32)
    ang = base + jnp.array([0.0, 180.0, 90.0, -90.0], F32)[jnp.clip(rank, 0, 3)]
    ang = (ang + 180.0) % 360.0 - 180.0
    start = s.en_pos[who]
    length = jax.vmap(_beam_length, in_axes=(None, 0, None))(start, ang, fly)
    return s._replace(
        lz_alive=s.lz_alive | put,
        lz_pos=jnp.where(put[:, None], start, s.lz_pos),
        lz_ang=jnp.where(put, ang, s.lz_ang), lz_len=jnp.where(put, length, s.lz_len),
        lz_half=jnp.where(put, s.en_lhalf[who], s.lz_half),
        lz_life=jnp.where(put, life[who], s.lz_life), lz_dmg=jnp.where(put, dmg, s.lz_dmg),
        lz_turn=jnp.where(put, turn, s.lz_turn), lz_follow=s.lz_follow & ~put,
        lz_wait=jnp.where(put, _uniform(k[3], cfg.beam_spin_still), s.lz_wait),
        lz_left=jnp.where(put, jnp.where(spins, life[who], 0.0), s.lz_left),
        lz_seen=jnp.where(put, C.LASER_UNSEEN, s.lz_seen))


def _spawn_laser(s: State, fire, lock_ang, follow, f_life, key, cfg, fly) -> State:
    """The first firing enemy's laser into a free slot (one per update): from the enemy
    along `lock_ang` (degrees; nan: toward the player now, along the nearest axis if it
    fires on axes), to the wall. v1.21: one of an enemy in `follow` turns after the player
    and lasts `f_life` updates, unless it is a flash."""
    L = C.LZ_MAX
    who = jnp.argmax(fire)
    free = ~s.lz_alive
    put = (jnp.arange(L) == jnp.argmax(free)) & fire.any() & free.any()
    start = s.en_pos[who]
    to = s.pl_pos - start
    horiz = jnp.abs(to[0]) >= jnp.abs(to[1])
    axis = jnp.where(horiz, jnp.where(to[0] >= 0, 0.0, 180.0), jnp.where(to[1] >= 0, 90.0, -90.0))
    ang = jnp.where(s.en_lcard[who], axis, jnp.degrees(jnp.arctan2(to[1], to[0]))).astype(F32)
    ang = jnp.where(jnp.isnan(lock_ang[who]), ang, lock_ang[who]).astype(F32)
    length = _beam_length(start, ang, fly)
    life = _uniform(key, cfg.laser_time)
    kf = jax.random.split(jax.random.fold_in(key, 1), 2)
    flash = (~s.en_lcard[who] & ~s.en_boss[who]
             & (jax.random.uniform(kf[0], ()) < cfg.laser_flash_prob))
    life = jnp.where(flash, _uniform(kf[1], cfg.laser_flash_time), life)
    follows = follow[who] & ~flash
    life = jnp.where(follows, f_life[who], life)
    kt = jax.random.split(jax.random.fold_in(key, 2), 2)
    dmg = jnp.where(s.en_boss[who], cfg.laser_damage_boss, 1).astype(jnp.int32)
    return s._replace(
        lz_alive=s.lz_alive | put,
        lz_pos=jnp.where(put[:, None], start, s.lz_pos),
        lz_ang=jnp.where(put, ang, s.lz_ang), lz_len=jnp.where(put, length, s.lz_len),
        lz_half=jnp.where(put, s.en_lhalf[who], s.lz_half),
        lz_life=jnp.where(put, life, s.lz_life), lz_dmg=jnp.where(put, dmg, s.lz_dmg),
        lz_turn=jnp.where(put, _uniform(kt[0], cfg.beam_follow_turn), s.lz_turn),
        lz_follow=jnp.where(put, follows, s.lz_follow),
        lz_wait=jnp.where(put, 0.0, s.lz_wait),
        lz_left=jnp.where(put, jnp.where(follows, _uniform(kt[1], cfg.beam_follow_time), 0.0),
                          s.lz_left),
        lz_seen=jnp.where(put, C.LASER_UNSEEN, s.lz_seen))


def _turn_beams(s: State, fly) -> State:
    """v1.21: one update of the beams that turn: steadily, or toward the player, no faster
    than `lz_turn`, until their time for it is up. They reach the wall wherever they point."""
    on = s.lz_alive & (s.lz_wait <= 0) & (s.lz_left > 0)
    to = s.pl_pos[None, :] - s.lz_pos
    off = _wrap(jnp.degrees(jnp.arctan2(to[:, 1], to[:, 0])) - s.lz_ang)
    turn = jnp.where(s.lz_follow, jnp.clip(off, -s.lz_turn, s.lz_turn), s.lz_turn)
    ang = jnp.where(on, _wrap(s.lz_ang + turn), s.lz_ang)
    length = jax.vmap(_beam_length, in_axes=(0, 0, None))(s.lz_pos, ang, fly)
    return s._replace(lz_ang=ang, lz_len=jnp.where(on, length, s.lz_len),
                      lz_wait=jnp.maximum(s.lz_wait - 1.0, 0.0),
                      lz_left=s.lz_left - on.astype(F32))


def _spawn_bomb(s: State, fire, key, cfg, walk) -> State:
    """The first bomber's troll bomb into a free slot (one per update), dropped at a random
    spot near the player (on the bomber if that spot is solid)."""
    B = C.BM_MAX
    k = jax.random.split(key, 6)
    who = jnp.argmax(fire)
    free = ~s.bm_alive
    put = (jnp.arange(B) == jnp.argmax(free)) & fire.any() & free.any()
    a = jax.random.uniform(k[0], (), F32, 0.0, 2 * jnp.pi)
    pos = s.pl_pos + _uniform(k[1], cfg.bomb_drop_dist) * jnp.stack([jnp.cos(a), jnp.sin(a)])
    c, r = R.tile_of(pos)
    pos = jnp.where(R.solid_at(walk, c, r), s.en_pos[who], pos)
    fuse = jnp.where(jax.random.uniform(k[2], ()) < cfg.bomb_long_fuse_prob,
                     _uniform(k[3], cfg.bomb_long_fuse), _uniform(k[4], cfg.bomb_fuse))
    dmg = jnp.where(jax.random.uniform(k[5], ()) < cfg.bomb_big_prob, 2, 1).astype(jnp.int32)
    return s._replace(
        bm_alive=s.bm_alive | put, bm_pos=jnp.where(put[:, None], pos, s.bm_pos),
        bm_age=jnp.where(put, 0.0, s.bm_age), bm_fuse=jnp.where(put, fuse, s.bm_fuse),
        bm_dmg=jnp.where(put, dmg, s.bm_dmg))


def _bombs(s: State):
    """Age the bombs; the ones whose fuse ran out explode. -> (state, hit, half-hearts)."""
    age = jnp.where(s.bm_alive, s.bm_age + 1.0, s.bm_age)
    explode = s.bm_alive & (age >= s.bm_fuse)
    near = jnp.linalg.norm(s.bm_pos - s.pl_pos, axis=-1) < C.BOMB_RADIUS
    boom = explode & near
    return (s._replace(bm_age=age, bm_alive=s.bm_alive & ~explode), boom.any(),
            jnp.max(jnp.where(boom, s.bm_dmg, 0)))


def _summon(s: State, summon, key, cfg) -> State:
    """The first summoning boss puts up to `boss_summon_n` minions (flies or chasers)
    into free enemy slots, inside its own body; each boss has a budget of minions."""
    E = C.E_MAX
    k = jax.random.split(key, 6)
    who = jnp.argmax(summon)
    any_ = summon.any()
    n = jnp.minimum(jax.random.randint(k[0], (), cfg.boss_summon_n[0], cfg.boss_summon_n[1] + 1),
                    s.en_summons[who]) * any_
    free = ~s.en_alive
    put = free & ((jnp.cumsum(free) - 1) < n)
    r = s.en_radius[who]
    pos = s.en_pos[who][None, :] + jax.random.uniform(k[1], (E, 2), F32, -1.0, 1.0) * r * 0.5
    # A flying boss (maybe over a pit) only puts out flies.
    flying = (jax.random.uniform(k[2], (E,)) < cfg.minion_fly_prob) | s.en_flying[who]
    speed = jnp.where(flying, _uniform(k[3], cfg.fly_speed, (E,)),
                      _uniform(k[4], cfg.chaser_speed, (E,)))
    hp = _uniform(k[5], cfg.minion_hp, (E,))
    radius = _uniform(jax.random.fold_in(key, 1), cfg.minion_radius, (E,))
    spent = (jnp.arange(E) == who) * put.sum()
    s = s._replace(en_summons=s.en_summons - spent.astype(jnp.int32))
    return _place(s, put, pos, flying, speed, hp, radius)


def _place(s: State, put, pos, flying, speed, hp, radius) -> State:
    """New flies (where `flying`) and chasers in the slots `put` (E,)."""
    E = C.E_MAX
    w = lambda new, old: jnp.where(put.reshape((E,) + (1,) * (old.ndim - 1)), new, old)  # noqa: E731
    i32 = lambda v: jnp.full(E, v, jnp.int32)  # noqa: E731
    f = lambda v: jnp.full(E, v, F32)  # noqa: E731
    b = lambda v: jnp.full(E, v, bool)  # noqa: E731
    return s._replace(
        en_alive=s.en_alive | put,
        en_arch=w(jnp.where(flying, C.ARCH_FLY, C.ARCH_CHASER).astype(jnp.int32), s.en_arch),
        en_pos=w(pos, s.en_pos), en_vel=w(jnp.zeros((E, 2), F32), s.en_vel),
        en_radius=w(radius, s.en_radius), en_hp=w(hp, s.en_hp), en_max_hp=w(hp, s.en_max_hp),
        en_speed=w(speed, s.en_speed), en_flying=w(flying, s.en_flying),
        en_timer=w(f(1000.0), s.en_timer), en_hop_left=w(f(0.0), s.en_hop_left),
        en_ghost=w(b(False), s.en_ghost), en_boss=w(b(False), s.en_boss),
        en_champion=w(b(False), s.en_champion), en_armed=w(b(False), s.en_armed),
        en_guard=w(i32(C.GUARD_NONE), s.en_guard), en_open=w(b(False), s.en_open),
        en_dash=w(f(0.0), s.en_dash), en_creep=w(i32(-1), s.en_creep),
        en_moves=w(i32(0), s.en_moves), en_move=w(i32(C.MOVE_BASE), s.en_move),
        en_laser=w(b(False), s.en_laser), en_bomber=w(b(False), s.en_bomber),
        en_explode=w(b(False), s.en_explode), en_lob=w(b(False), s.en_lob),
        en_parent=w(i32(-1), s.en_parent), en_link=w(i32(C.LINK_NONE), s.en_link),
        en_burrow=w(b(False), s.en_burrow), en_under=w(b(False), s.en_under),
        en_aimed=w(b(False), s.en_aimed), en_ambush=w(b(False), s.en_ambush),
        en_proc=w(b(False), s.en_proc),
        en_trig=w(b(False), s.en_trig), en_wind=w(f(0.0), s.en_wind),
        en_hold=w(f(0.0), s.en_hold), en_cling=w(i32(-1), s.en_cling),
        en_crawl=w(b(False), s.en_crawl), en_patrol=w(i32(-1), s.en_patrol),
        en_summons=w(i32(0), s.en_summons),
        en_split=w(i32(0), s.en_split), en_spawn_gap=w(f(0.0), s.en_spawn_gap),
        en_code=w(i32(-1), s.en_code), en_born=w(i32(s.frame), s.en_born),
    )


def _offspring(s: State, dead: State, died, key, cfg) -> State:
    """The children of the splitters that just died (`died`, their values in `dead`) and of
    the spawners whose time came, into free slots; the ones that don't fit are skipped."""
    E = C.E_MAX
    k = jax.random.split(key, 6)
    spawner = s.en_alive & (s.en_spawn_gap > 0) & (s.en_summons > 0) & ~s.en_under
    t = jnp.where(spawner, s.en_spawn_t - 1.0, s.en_spawn_t)
    fire = spawner & (t <= 0)
    batch = jax.random.randint(k[0], (E,), cfg.spawn_batch[0], cfg.spawn_batch[1] + 1)
    out = jnp.where(fire, jnp.minimum(batch, s.en_summons), 0)
    s = s._replace(en_spawn_t=jnp.where(fire, s.en_spawn_gap, t),
                   en_summons=(s.en_summons - out).astype(jnp.int32))
    split = jnp.where(died, dead.en_split, 0)
    n = split + out                                   # a dead enemy puts out nothing
    pick = lambda a, b: jnp.where(died.reshape((E,) + (1,) * (a.ndim - 1)), a, b)  # noqa: E731
    at, up = pick(dead.en_pos, s.en_pos), pick(dead.en_flying, s.en_flying)
    big, hp = pick(dead.en_radius, s.en_radius), pick(dead.en_child_hp, s.en_child_hp)
    free = ~s.en_alive
    rank = jnp.cumsum(free) - 1
    upto = jnp.cumsum(n)
    put = free & (rank < upto[-1])
    who = jnp.clip(jnp.searchsorted(upto, rank, side="right"), 0, E - 1)    # its parent
    pos = at[who] + jax.random.uniform(k[1], (E, 2), F32, -1.0, 1.0) * big[who][:, None] * 0.5
    # A flying parent (maybe over a pit) only puts out flies.
    flying = (jax.random.uniform(k[2], (E,)) < cfg.minion_fly_prob) | up[who]
    speed = jnp.where(flying, _uniform(k[3], cfg.fly_speed, (E,)),
                      _uniform(k[4], cfg.chaser_speed, (E,)))
    radius = _uniform(k[5], cfg.minion_radius, (E,))
    return _place(s, put, pos, flying, speed, hp[who], radius)


def _spawn_projectiles(s: State, fire, aim, key, cfg, force_ring=None):
    """Each firing enemy's pattern (one aimed shot, an aimed spread, or a ring) into
    free projectile slots; shots that don't fit are dropped. `force_ring` (E,) fires a
    ring of at least SLAM_RING_MIN shots instead (a slam's landing).

    Height, fall speed/acceleration and the curved flag are drawn per shot so the
    policy sees real-looking values; they don't change the sim's straight flight.
    """
    E, K = fire.shape[0], C.SHOTS_MAX
    k_i = jnp.arange(K, dtype=F32)[None, :]
    force = jnp.zeros(E, bool) if force_ring is None else force_ring
    n_shots = jnp.where(force, jnp.clip(s.en_n_shots, C.SLAM_RING_MIN, K), s.en_n_shots)
    n = n_shots.astype(F32)[:, None]
    spread_off = (k_i - (n - 1) / 2) * s.en_spread[:, None]
    ring_off = 2 * jnp.pi * k_i / n
    a0 = jnp.arctan2(aim[:, 1], aim[:, 0])[:, None]
    theta = a0 + jnp.where((s.en_ring | force)[:, None], ring_off, spread_off)
    speed = jnp.broadcast_to(s.en_proj_speed[:, None], (E, K))
    pos = jnp.broadcast_to(s.en_pos[:, None, :], (E, K, 2))

    # v1.13 procedural volleys: a fresh shape, count, arc, rotation and per-shot speeds.
    kp = jax.random.split(jax.random.fold_in(key, 11), 9)
    proc = s.en_proc & ~force
    shape = jax.random.categorical(kp[0], jnp.log(jnp.array(cfg.proc_shape_probs, F32)),
                                   shape=(E,))[:, None]
    pn = jax.random.randint(kp[1], (E,), cfg.proc_shots[0], cfg.proc_shots[1] + 1)
    pnf = pn.astype(F32)[:, None]
    arc = _uniform(kp[2], cfg.proc_arc, (E,))[:, None]
    off = a0 + cfg.proc_aim_off * jax.random.normal(kp[3], (E, 1), F32)
    frac = k_i / jnp.maximum(pnf - 1, 1.0)                      # 0..1 across the volley
    fan = off + (frac - 0.5) * arc
    ring = off + 2 * jnp.pi * k_i / pnf
    spray = off + (jax.random.uniform(kp[4], (E, K), F32) - 0.5) * arc
    p_theta = jnp.select([shape == 0, shape == 1, shape == 2], [fan, ring, spray], off)
    var = jax.random.uniform(kp[5], (E, K), F32, 1 - cfg.proc_speed_var, 1 + cfg.proc_speed_var)
    slow = _uniform(kp[6], cfg.proc_stream_slow, (E,))[:, None]
    stream = 1.0 - (1.0 - slow) * frac                          # fastest first
    p_speed = s.en_proj_speed[:, None] * jnp.where(shape == 3, stream, var)
    jit = jax.random.uniform(kp[7], (E, K, 2), F32, -1.0, 1.0)
    p_pos = s.en_pos[:, None, :] + jit * (cfg.proc_origin * s.en_radius)[:, None, None]
    theta = jnp.where(proc[:, None], p_theta, theta)
    speed = jnp.where(proc[:, None], p_speed, speed)
    pos = jnp.where(proc[:, None, None], p_pos, pos).reshape(E * K, 2)
    n = jnp.where(proc[:, None], pnf, n)
    vel = jnp.stack([jnp.cos(theta) * speed, jnp.sin(theta) * speed], -1).reshape(E * K, 2)
    fire = (fire[:, None] & (k_i < n)).reshape(E * K)

    N = E * K
    k = jax.random.split(key, 5)
    height = _uniform(k[0], cfg.proj_height, (N,))
    fall = _uniform(k[1], cfg.proj_fall_speed, (N,))
    accel = jnp.where(jax.random.uniform(k[2], (N,)) < cfg.proj_fall_accel_prob,
                      _uniform(k[3], cfg.proj_fall_accel, (N,)), 0.0)
    boss = jnp.repeat(s.en_boss, K)
    kt = jax.random.split(jax.random.fold_in(key, 7), 6)
    homing = jax.random.uniform(kt[0], (N,)) < jnp.where(boss, cfg.boss_homing_prob,
                                                         cfg.proj_homing_prob)
    curved = ~homing & (jax.random.uniform(k[4], (N,)) < jnp.where(
        boss, cfg.boss_curved_prob, cfg.proj_curved_prob))
    orbit = jax.random.uniform(kt[1], (N,)) < cfg.orbit_turn_prob
    side = jnp.where(jax.random.uniform(kt[2], (N,)) < 0.5, 1.0, -1.0)
    turn = jnp.where(homing, _uniform(kt[3], cfg.homing_turn, (N,)),
                     jnp.where(orbit, _uniform(kt[4], cfg.orbit_turn, (N,)),
                               _uniform(kt[5], cfg.curve_turn, (N,))) * side)
    turn = jnp.where(homing | curved, turn, 0.0).astype(F32)
    life = C.PROJ_LIFE
    boom = jnp.zeros(N, bool)
    if _lobs(cfg):
        boom = jnp.repeat(s.en_lob & ~force, K)
        t = jnp.round(_uniform(jax.random.fold_in(key, 12), cfg.lob_time, (N,)))
        life = jnp.where(boom, t, C.PROJ_LIFE).astype(jnp.int32)
        # The fall speed that brings it down to the floor after `t` updates.
        g = (1 - C.LOB_DRAG ** t) / (1 - C.LOB_DRAG)
        up = (-C.LOB_HEIGHT - C.LOB_ACCEL * (t - g) / (1 - C.LOB_DRAG)) / g
        height = jnp.where(boom, C.LOB_HEIGHT, height)
        fall, accel = jnp.where(boom, up, fall), jnp.where(boom, C.LOB_ACCEL, accel)
        homing, curved = homing & ~boom, curved & ~boom
        turn = jnp.where(boom, 0.0, turn)
    P = C.P_MAX
    order = jnp.argsort(s.pr_alive, stable=True)          # free slots first
    rank = jnp.cumsum(fire) - 1
    slot = jnp.where(fire & (rank < (~s.pr_alive).sum()), order[jnp.clip(rank, 0, P - 1)], P)
    return s._replace(
        pr_alive=s.pr_alive.at[slot].set(True, mode="drop"),
        pr_pos=s.pr_pos.at[slot].set(pos, mode="drop"),
        pr_vel=s.pr_vel.at[slot].set(vel, mode="drop"),
        pr_radius=s.pr_radius.at[slot].set(C.PROJ_RADIUS, mode="drop"),
        pr_life=s.pr_life.at[slot].set(life, mode="drop"),
        pr_height=s.pr_height.at[slot].set(height, mode="drop"),
        pr_fall_speed=s.pr_fall_speed.at[slot].set(fall, mode="drop"),
        pr_fall_accel=s.pr_fall_accel.at[slot].set(accel, mode="drop"),
        pr_curved=s.pr_curved.at[slot].set(curved, mode="drop"),
        pr_homing=s.pr_homing.at[slot].set(homing, mode="drop"),
        pr_turn=s.pr_turn.at[slot].set(turn, mode="drop"),
        pr_boom=s.pr_boom.at[slot].set(boom, mode="drop"),
    )



def _projectiles(s: State, shot_solid, cfg):
    """Fly the enemies' shots -> (state, () bool: one exploded in reach of the player)."""
    # Curving shots turn at their own rate; homing ones toward the player, at most theirs.
    to = s.pl_pos[None, :] - s.pr_pos
    want = jnp.arctan2(to[:, 1], to[:, 0]) - jnp.arctan2(s.pr_vel[:, 1], s.pr_vel[:, 0])
    want = (want + jnp.pi) % (2 * jnp.pi) - jnp.pi
    lim = jnp.deg2rad(jnp.abs(s.pr_turn))
    rot = jnp.where(s.pr_homing, jnp.clip(want, -lim, lim),
                    jnp.where(s.pr_curved, jnp.deg2rad(s.pr_turn), 0.0))
    c, si = jnp.cos(rot), jnp.sin(rot)
    vel = jnp.stack([c * s.pr_vel[:, 0] - si * s.pr_vel[:, 1],
                     si * s.pr_vel[:, 0] + c * s.pr_vel[:, 1]], -1)
    s = s._replace(pr_vel=jnp.where(s.pr_alive[:, None], vel, s.pr_vel))
    pos = s.pr_pos + s.pr_vel
    life = s.pr_life - 1
    c, r = R.tile_of(pos)
    alive = s.pr_alive & (life > 0) & ~R.solid_at(shot_solid, c, r)
    boom = jnp.bool_(False)
    if _lobs(cfg):
        # Lobbed shots rise and fall, and go off where they land or meet a wall.
        near = jnp.linalg.norm(pos - s.pl_pos, axis=-1) < C.BOMB_RADIUS
        boom = (s.pr_alive & s.pr_boom & ~alive & near).any()
        fall = C.LOB_DRAG * s.pr_fall_speed + s.pr_fall_accel
        s = s._replace(pr_height=jnp.where(s.pr_boom, s.pr_height + s.pr_fall_speed, s.pr_height),
                       pr_fall_speed=jnp.where(s.pr_boom, fall, s.pr_fall_speed))
    return s._replace(pr_pos=pos, pr_life=life, pr_alive=alive), boom


def _player_damage(s: State, boom, boom_dmg):
    d_e = jnp.linalg.norm(s.en_pos - s.pl_pos, axis=-1)
    contact = s.en_alive & _tangible(s) & (d_e < s.en_radius + s.pl_radius)
    d_p = jnp.linalg.norm(s.pr_pos - s.pl_pos, axis=-1)
    proj = s.pr_alive & ~s.pr_boom & (d_p < s.pr_radius + s.pl_radius)   # lobs pass overhead
    # Tiles: touching a fireplace burns; standing on spikes (the hitbox's inner half
    # over the tile) costs a full heart.
    rows = jnp.arange(s.tiles.shape[0])[:, None] * C.TILE
    cols = jnp.arange(s.tiles.shape[1])[None, :] * C.TILE
    ax, ay = jnp.abs(cols - s.pl_pos[0]), jnp.abs(rows - s.pl_pos[1])
    reach = C.TILE / 2 + s.pl_radius + 1.0
    fire = ((s.tiles == C.FIRE) & (ax < reach) & (ay < reach)).any()
    inner = C.TILE / 2 + s.pl_radius / 2
    up = ((s.tiles == C.SPIKES) | ((s.tiles == C.SPIKES_CYCLE)
                                   & C.spikes_up(s.frame, s.frame0, s.spike_phase)))
    spikes = (up & (ax < inner) & (ay < inner)).any()
    acid = (_on_creep(s) & (s.cr_kind == C.CREEP_DAMAGE)).any()
    # Lasers: the player's hitbox touches the beam (a segment `lz_half` wide).
    rel = s.pl_pos[None, :] - s.lz_pos
    rad = jnp.deg2rad(s.lz_ang)
    ld = jnp.stack([jnp.cos(rad), jnp.sin(rad)], -1)
    along = jnp.clip((rel * ld).sum(-1), 0.0, s.lz_len)
    beam = s.lz_alive & (jnp.linalg.norm(rel - ld * along[:, None], axis=-1)
                         < s.lz_half + s.pl_radius)
    hit = ((contact.any() | proj.any() | fire | spikes | acid | beam.any() | boom)
           & (s.pl_iframes <= 0))
    # Projectiles that touch the player are absorbed even during invincibility [VERIFY].
    s = s._replace(pr_alive=s.pr_alive & ~proj)
    amount = jnp.maximum(jnp.where(spikes, C.SPIKE_DAMAGE, jnp.where(fire, C.FIRE_DAMAGE, 1)),
                         jnp.maximum(jnp.max(jnp.where(beam, s.lz_dmg, 0)),
                                     jnp.where(boom, boom_dmg, 0)))
    s = s._replace(lz_life=s.lz_life - 1.0)
    s = s._replace(lz_alive=s.lz_alive & (s.lz_life > 0))
    return _take_hit(s, hit, amount), hit


def _take_hit(s: State, hit, amount) -> State:
    """`amount` half-hearts, soul hearts first, then invincibility frames."""
    dmg = hit.astype(jnp.int32) * amount
    from_soul = jnp.minimum(dmg, s.pl_soul)
    return s._replace(
        pl_soul=s.pl_soul - from_soul,
        pl_hearts=s.pl_hearts - (dmg - from_soul),
        pl_iframes=jnp.where(hit, C.IFRAMES_ON_HIT, jnp.maximum(s.pl_iframes - 1, 0)),
    )


def _creep(s: State, key, cfg) -> State:
    """Age the blobs; trail enemies drop one every CREEP_TRAIL_EVERY updates where they
    stand, into free slots first, then over the oldest."""
    life = s.cr_life - 1.0
    alive = s.cr_alive & (life > 0)
    trail = s.en_alive & (s.en_creep >= 0)
    cd = jnp.where(trail, s.en_creep_cd - 1.0, s.en_creep_cd)
    drop = trail & (cd <= 0)
    cd = jnp.where(drop, C.CREEP_TRAIL_EVERY, cd)
    order = jnp.argsort(jnp.where(alive, life, -1.0), stable=True)   # free, then oldest
    rank = jnp.cumsum(drop) - 1
    CM = C.C_MAX
    slot = jnp.where(drop & (rank < CM), order[jnp.clip(rank, 0, CM - 1)], CM)
    new_life = _uniform(key, cfg.creep_life, drop.shape)
    return s._replace(
        en_creep_cd=cd,
        cr_alive=alive.at[slot].set(True, mode="drop"),
        cr_pos=s.cr_pos.at[slot].set(s.en_pos, mode="drop"),
        cr_radius=s.cr_radius.at[slot].set(s.en_creep_size, mode="drop"),
        cr_life=life.at[slot].set(new_life, mode="drop"),
        cr_kind=s.cr_kind.at[slot].set(s.en_creep, mode="drop"),
    )


def _update(s: State, move, shoot, key, cfg, field):
    walk, fly, shot = R.solid_masks(s.tiles)
    s = _player_move(s, move, walk)
    s, aimless = _player_fire(s, shoot, cfg)
    alive0 = s.en_alive
    s, dealt, blocked, boom_t = _tears(s, shot, cfg)
    hurt = s                        # the dead still in their slots, for what they leave
    # Exploding enemies killed by this update's tears go off where they died.
    died = alive0 & ~s.en_alive & s.en_explode
    boom_e = (died & (jnp.linalg.norm(s.en_pos - s.pl_pos, axis=-1) < C.BOMB_RADIUS)).any()
    pos0 = s.en_pos
    if _beams_turn(cfg):
        s = _turn_beams(s, fly)
    s = _enemies(s, key, walk, fly, cfg, field)
    s = _links(s, pos0, jax.random.fold_in(key, 21), cfg)
    s = _creep(s, jax.random.fold_in(key, 11), cfg)
    s, boom_p = _projectiles(s, shot, cfg)
    s, boom_b, boom_dmg = _bombs(s)
    boom_dmg = jnp.maximum(boom_dmg, jnp.maximum((boom_e | boom_p).astype(jnp.int32),
                                                 boom_t * cfg.explosive_damage))
    s, hit = _player_damage(s, boom_e | boom_b | boom_t | boom_p, boom_dmg)
    if _offspringing(cfg):          # after the damage: they can't touch him before he sees them
        s = _offspring(s, hurt, alive0 & ~hurt.en_alive, jax.random.fold_in(key, 53), cfg)
    return s._replace(frame=s.frame + 1), dealt, hit, blocked, aimless


# --------------------------------------------------------------------------- step

@partial(jax.jit, static_argnames="cfg")
def step(state: State, action: jax.Array, key: jax.Array, cfg: C.SimConfig = DEFAULT_CFG):
    move, shoot = action[0], action[1]
    s, dealt, hits, blocked, aimless = state, F32(0.0), jnp.int32(0), F32(0.0), F32(0.0)
    # Walking distance to the player's tile, once per decision (the player moves under
    # a tile in that time); chasers follow it.
    pc, pr = R.tile_of(state.pl_pos)
    field = R.walk_field(~R.solid_masks(state.tiles)[0], pc, pr)
    for k in jax.random.split(key, S.DECISION_INTERVAL):
        s, d, h, b, a = _update(s, move, shoot, k, cfg, field)
        dealt, hits, blocked = dealt + d, hits + h.astype(jnp.int32), blocked + b
        aimless = aimless + a.astype(F32)
    s = s._replace(prev_move=move.astype(jnp.int32), prev_shoot=shoot.astype(jnp.int32),
                   steps=s.steps + 1)

    cleared = ~(s.en_alive & (s.en_guard != C.GUARD_NEVER)).any()
    s = s._replace(en_alive=s.en_alive & ~cleared)     # the unkillable ones die with the room
    path, pdist = path_hint(s)
    s = track(s._replace(pl_path=path, pl_pdist=pdist))
    # Progress along the walking path to the nearest enemy, as a potential (see SimConfig).
    span = cfg.progress_far - cfg.progress_near
    phi = lambda d: -jnp.clip(d - cfg.progress_near, 0.0, span)  # noqa: E731
    steady = ((state.en_alive == s.en_alive).all() & (state.pl_pdist < pathing.FAR)
              # ... or takes the slot of one that left it children
              & ((state.en_born == s.en_born).all() if _offspringing(cfg) else True)
              & (pdist < pathing.FAR))
    progress = jnp.where(steady, phi(pdist) - phi(state.pl_pdist), 0.0)
    # Standoff: too long since anything was hurt, though something could have been.
    could = engageable(s, cfg.guard_tear_hold)
    s = s._replace(dry=jnp.where(dealt > 0, 0, state.dry + could))
    standoff = (could & (s.dry > cfg.standoff_after)).astype(F32)
    dead = s.pl_hearts + s.pl_soul <= 0
    timeout = s.steps >= cfg.max_steps
    reward = (cfg.reward_hit * hits
              + cfg.reward_damage * dealt / jnp.maximum(s.room_hp, 1e-6)
              + cfg.reward_clear * cleared
              + cfg.reward_death * dead
              + cfg.reward_blocked * blocked
              + cfg.reward_progress * progress
              + cfg.reward_aimless * aimless
              + cfg.reward_standoff * standoff
              + cfg.reward_time)
    done = cleared | dead | timeout
    info = {"hits": hits, "dealt": dealt, "cleared": cleared, "dead": dead, "timeout": timeout,
            "blocked": blocked, "aimless": aimless, "progress": progress,
            "standoff": standoff}
    return s, observe(s), reward.astype(F32), done, info
