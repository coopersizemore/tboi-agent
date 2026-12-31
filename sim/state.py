"""The simulator state: a NamedTuple of fixed-size arrays (a JAX pytree).

No JAX import: the fields can hold NumPy arrays too, which is how `sim/raw.py`
reads a state on the CPU. Shapes for one environment are given below; batched
states add a leading axis to every field.
"""

from __future__ import annotations

from typing import Any, NamedTuple

Array = Any


class State(NamedTuple):
    tiles: Array          # (H, W) int32 tile codes (config.FLOOR, WALL, ...)
    tile_hp: Array        # (H, W) float32: poop hits left / fireplace HP (0 elsewhere)

    # Player.
    pl_pos: Array         # (2,) world units
    pl_vel: Array         # (2,) world units per update
    pl_hearts: Array      # () int32, half-hearts
    pl_max_hearts: Array  # () int32
    pl_iframes: Array     # () int32, updates left
    pl_fire_cd: Array     # () float32, updates until the next tear may fire
    pl_speed: Array       # () float32, MoveSpeed
    pl_fire_delay: Array  # () float32, MaxFireDelay
    pl_shot_speed: Array  # () float32
    pl_range: Array       # () float32, world units
    pl_damage: Array      # () float32
    pl_soul: Array        # () int32 soul half-hearts (lost before red)
    pl_radius: Array      # () float32 hitbox
    pl_active: Array      # () int32 active item id (0 = none); input only
    pl_active_charge: Array  # () int32
    pl_active_max: Array  # () int32
    prev_move: Array      # () int32, the last action (encoded as `prev_*`)
    prev_shoot: Array     # () int32
    pl_path: Array        # (4,) schema v7 path_dx, path_dy, path_dist, path_none
    pl_pdist: Array       # () float32 walking path to the nearest enemy, tiles (pathing.FAR: none)

    pl_explosive: Array   # () bool: tears explode where they end, hurting the player (v1.15)

    # Enemies [E_MAX].
    en_alive: Array       # bool
    en_arch: Array        # int32 archetype id
    en_pos: Array         # (E, 2)
    en_vel: Array         # (E, 2)
    en_radius: Array
    en_hp: Array
    en_max_hp: Array
    en_speed: Array
    en_flying: Array      # bool
    en_timer: Array       # float32 updates until the next shot (shooters) or hop (hoppers)
    en_period: Array      # shooters: updates between shots; hoppers: rest between hops
    en_telegraph: Array
    en_proj_speed: Array
    en_hop_left: Array    # float32 updates left in the current hop (0 = on the ground)
    en_hop_dur: Array     # updates per hop
    en_hop_range: Array   # longest hop, world units
    en_aim_err: Array     # std of the landing spot around the player, world units
    en_ghost: Array       # bool: intangible while in the air
    en_hop_height: Array  # peak height of a ghost hop, world units
    en_boss: Array        # bool `is_boss` (more HP, bigger, usually armed)
    en_champion: Array    # bool `is_champion` (more HP)
    en_n_shots: Array     # int32 shots per volley (shooters): 1, a spread, or a ring
    en_spread: Array      # float32 radians between spread shots
    en_ring: Array        # bool: the volley is a ring around the shooter, not aimed
    en_armed: Array       # bool: a mover (not ARCH_SHOOTER) that also shoots
    en_gun_t: Array       # float32 armed movers: updates until the next volley
    en_gun_period: Array  # float32 armed movers: updates between volleys
    en_guard: Array       # int32 config.GUARD_*: when it can be hurt
    en_open: Array        # bool: a TIMED / NEAR guard is open (hurtable) now
    en_gtimer: Array      # float32 updates left in the guard's current phase
    en_gopen: Array       # updates a guard stays open
    en_gclosed: Array     # updates a guard stays closed (NEAR: at least)
    en_gtrigger: Array    # NEAR: player distance that opens it, world units
    en_dir: Array         # (E, 2) chargers: unit axis direction (wandering or charging)
    en_dash: Array        # float32 chargers: updates left in the current charge (0 = none)
    en_turn: Array        # float32 chargers: updates until the next wander turn
    en_charge_speed: Array
    en_align: Array       # chargers: charge when the player is this lined up on an axis
    en_charge_range: Array
    en_creep: Array       # int32 creep kind the enemy trails (config.CREEP_*), -1 = none
    en_creep_cd: Array    # float32 updates until its next blob
    en_creep_size: Array  # radius of its blobs
    en_moves: Array       # int32 bosses: bit i set = knows config.BOSS_MOVES[i] (0 = none)
    en_move: Array        # int32 config.MOVE_*: what the boss is doing now
    en_mnext: Array       # int32 the move a windup leads to
    en_mtimer: Array      # float32 updates left: base stretch, windup, gap to the next volley
    en_mcount: Array      # float32 burst volleys left
    en_summons: Array     # int32 minions the boss may still summon
    en_laser: Array       # bool: its volleys are a laser (v1.9)
    en_lcard: Array       # bool: its lasers go along the axis nearest the player
    en_lhalf: Array       # float32 its lasers' half-width, world units
    en_shown: Array       # bool: a laser enemy whose line the observation shows (v1.20)
    en_locked: Array      # bool: charging a laser whose line is fixed, in `en_tdir` (v1.20)
    en_bomber: Array      # bool: its volleys are a troll bomb dropped near the player
    en_explode: Array     # bool: explodes when it dies (Boom Fly)
    en_parent: Array      # int32 slot it is attached to, -1 if free (v1.10)
    en_link: Array        # int32 config.LINK_*: none, worm segment, orbiter
    en_gap: Array         # float32 rope length to the parent (segment) or orbit radius
    en_orbit: Array       # float32 orbit angle, radians
    en_ospeed: Array      # float32 orbit speed (rad/update), or a segment's own speed for
                          #   when its parent dies and it becomes a head
    en_burrow: Array      # bool: a worm head that dives underground now and then
    en_under: Array       # bool: underground now (intangible, invulnerable)
    en_btimer: Array      # float32 updates to the next dive or surfacing
    en_aimed: Array       # bool: a charger whose dashes aim at the player, any direction (v1.12)
    en_ambush: Array      # bool: an aimed charger that hides underground between dashes,
                          #   surfacing within `en_gap` of the player (v1.12)
    en_proc: Array        # bool: each volley is drawn fresh (shape, count, arc, speeds) (v1.13)
    en_trig: Array        # bool: attacks when lined up with the player, along the axis fixed
                          #   when the charge starts (v1.14); `en_timer` is then its rest
    en_wind: Array        # float32 updates left charging (0 = not charging)
    en_wdur: Array        # float32 updates a charge takes
    en_hold: Array        # float32 updates left standing still behind its own beam
    en_tdir: Array        # (E, 2) unit axis of the current attack, or line of the laser
    en_beams: Array       # int32 beams per attack (1, 2, 4), 0 = shots
    en_cling: Array       # int32 wall it clings to (config.CLING_*), -1 = none (v1.14)
    en_patrol: Array      # int32 wall a boss flies along (config.CLING_*), -1 = none (v1.21)
    en_crawl: Array       # bool: a clinger that wanders and attacks on a timer
    en_lob: Array         # bool: its shots are single lobbed ones that explode (T15)
    en_split: Array       # int32 children it leaves when it dies (v1.19)
    en_child_hp: Array    # float32 HP of each of its children, split or spawned
    en_spawn_gap: Array   # float32 updates between the children it puts out (0 = none);
                          #   how many are left is `en_summons`
    en_spawn_t: Array     # float32 updates to the next one

    # What an observer has seen of each enemy so far (schema v8; bridge/tracks.py, `env.track`).
    en_born: Array        # int32 frame it appeared
    en_code: Array        # int32 bits: attacking, jumping, intangible, invulnerable; -1 = new
    en_since: Array       # float32 updates since `en_code` last changed
    en_baxis: Array       # (E, 2) axis nearest the player when the attack was first seen
                          #   (`en_shown` ones that aim: the direction to him)
    en_fired: Array       # bool: a beam has come out of it during this attack

    # Enemy projectiles [P_MAX].
    pr_alive: Array
    pr_pos: Array         # (P, 2)
    pr_vel: Array         # (P, 2)
    pr_radius: Array
    pr_life: Array        # int32 updates left
    pr_height: Array      # float32 (negative = above the floor); input only
    pr_fall_speed: Array  # float32; input only
    pr_fall_accel: Array  # float32; input only
    pr_curved: Array      # bool: curves at a constant rate `pr_turn` (v1.10)
    pr_homing: Array      # bool: turns toward the player, at most `pr_turn` per update
    pr_turn: Array        # float32 degrees per update (signed for curving shots)
    pr_boom: Array        # bool: lobbed; explodes where it ends, harmless until then (T15)

    # Player tears [T_MAX].
    te_alive: Array
    te_pos: Array         # (T, 2)
    te_vel: Array         # (T, 2)
    te_life: Array        # float32 updates left
    te_damage: Array

    # Enemy lasers [LZ_MAX]: from `lz_pos` along `lz_ang` for `lz_len`, anchored where fired.
    lz_alive: Array
    lz_pos: Array         # (L, 2) start
    lz_ang: Array         # degrees, screen axes (0 = right, 90 = down)
    lz_len: Array         # world units
    lz_half: Array        # half-width, world units
    lz_life: Array        # float32 updates left
    lz_dmg: Array         # int32 half-hearts
    lz_turn: Array        # float32 degrees per update it turns (signed); after him: at most (v1.21)
    lz_follow: Array      # bool: turns after the player, else steadily
    lz_wait: Array        # float32 updates until it starts to turn
    lz_left: Array        # float32 updates of turning left
    lz_seen: Array        # float32 its angle in the last observation (LASER_UNSEEN: none yet)
    lz_rate: Array        # float32 degrees per update it turned between the last two

    # Troll bombs [BM_MAX].
    bm_alive: Array
    bm_pos: Array         # (B, 2)
    bm_age: Array         # float32 updates since dropped (whole numbers)
    bm_fuse: Array        # float32 goes off at this age
    bm_dmg: Array         # int32 half-hearts

    # Creep [C_MAX]: circles on the floor.
    cr_alive: Array
    cr_pos: Array         # (C, 2)
    cr_radius: Array
    cr_life: Array        # float32 updates left
    cr_kind: Array        # int32 config.CREEP_*
    creep_slow: Array     # () float32 top-speed multiplier on slowing creep (per room)

    # Episode.
    rooms_left: Array     # () int32 rooms left in the sequence, this one included
    frame0: Array         # () int32 `frame` at reset
    spike_phase: Array    # (H, W) int32 even, retracting spikes (config.spikes_up)
    frame: Array          # () int32 game updates since the room started
    steps: Array          # () int32 decision steps
    dry: Array            # () int32 decision steps since an enemy was last hurt (env.engageable)
    room_hp: Array        # () float32 total enemy HP at the start (reward scale)
    room_shape: Array     # () int32 RoomShape reported (1 = 1x1); input only
