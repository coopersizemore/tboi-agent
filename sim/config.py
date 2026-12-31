"""Static simulator configuration and measured constants (SPEC §11.3–11.6).

Pure Python (no JAX) so the Windows side and `sim/raw.py` can import it.

Internal units: positions in world units with the origin at the center of grid
tile (0, 0) (the game's `g0`), so tile (col, row) has its center at
(40*col, 40*row). Velocities are world units per game update for every entity.

Measured from the demo logs (2026-12-19, `docs/spikes.md` "M4 sim constants"):
- The player moves 2 x `Velocity` world units per update, but NPCs, enemy
  projectiles and tears move 1 x `Velocity`. `raw.py` converts back to the game's
  `Velocity` with PLAYER_RAW_PER_WORLD / OTHER_RAW_PER_WORLD.
- Tears: `Velocity` = 10 x ShotSpeed along the firing axis, plus 0.49 x the player's
  parallel `Velocity` and 0.96 x its perpendicular `Velocity`. Size about 7.
  They travel about Range world units (lifetime ~24 updates at Range 260).
- Enemy projectiles: |Velocity| median 8.9 (p10 5.1, p90 10), Size 5, Height about -23.
- NPCs (|Velocity| p50/p90, Size): Gaper 3.0/4.7, 13; Attack Fly 2.7/4.3, 17;
  Horf stationary, 13; Fatty 1.9, 13.
- Hoppers (type 29, rooms with one hopper; 189 hops of var 0): a hop lasts ~16
  updates (p25-p75 12-18) and covers ~70 units (p90 91; Trites up to ~160), aimed
  roughly at the player (median cosine 0.63), with ~12 updates (8-18) of rest
  between hops. They stay tangible (collision class 2), in NpcState MOVE, with no
  height. Intangible jumps with a landing zone (Monstro, leapers) are the
  `ghost` variant: NpcState JUMP, collision class 0 and an arc height in the air.
"""

from __future__ import annotations

from dataclasses import dataclass

from bridge import schema as S

TILE = S.TILE
ROOM_W, ROOM_H = 15, 9                 # 1x1 room incl. walls (13x7 floor)
GRID_W, GRID_H = 28, 16                # every sim room is laid out in a grid this size

# Tile codes of State.tiles.
FLOOR, WALL, ROCK, PIT, DOOR, POOP, FIRE, SPIKES = 0, 1, 2, 3, 4, 5, 6, 7
# Solid to everything. VOID: the cut-out quarter of an L room, inside the real room grid
# behind its wall (the game reports it as plain floor, so it encodes as floor). OUTSIDE:
# the padding past a smaller room's grid (not sent; the encoder shows it as wall).
VOID, OUTSIDE = 8, 9
# Retracting spikes (v1.15): SPIKE_PERIOD updates up, then as long down; `spike_phase` per tile.
SPIKES_CYCLE = 10
# Poop takes 4 tear hits (grid State 0 -> 250 -> 500 -> 750 -> 1000 = gone, collision 0);
# fireplaces have 5 HP and lose tear damage (all variants in the logs). Both block
# walkers, tears and shots until destroyed. Fires burn on contact (half a heart),
# spikes cost a full heart (DAMAGE_SPIKES, amount 2) while stood on.
POOP_HITS = 4.0
FIRE_HP = 5.0
SPIKE_DAMAGE = 2
SPIKE_WAVE = 12                        # updates between neighbors in "wave" rooms (logged)
FIRE_DAMAGE = 1
# Door positions (col, row) in the wall ring: top, left, right, bottom. Doors are
# closed during combat, so they are solid and encode as `door_closed`.
DOOR_TILES = ((7, 0), (0, 4), (14, 4), (7, 8))

# Room layouts the sim generates, by RoomShape (schema.ROOM_SHAPES index + 1): grid
# (h, w) and the missing quarter of an L. Measured from logged grids (2026-12-20): 1x2
# is 15x16, 2x1 28x9, 2x2 and the Ls 28x16; an L's cut-out quarter is 13x7 tiles of
# plain floor behind a wall at col 13 or 14 and row 7 or 8, e.g. LTL (shape 9): rows
# 0-6, cols 0-12 cut out, wall along row 7 (cols 0-13) and col 13 (rows 0-7).
# The narrow shapes (IH, IV, IIV, IIH) aren't laid out; their flag can still be reported
# on a 1x1 layout (`shape_narrow_prob`), so the input isn't new to the policy.
LAYOUTS = {1: (9, 15, None), 4: (16, 15, None), 6: (9, 28, None), 8: (16, 28, None),
           9: (16, 28, "TL"), 10: (16, 28, "TR"), 11: (16, 28, "BL"), 12: (16, 28, "BR")}
LAYOUT_SHAPES = tuple(LAYOUTS)         # SimConfig.shape_probs order
NARROW_SHAPES = (2, 3, 5, 7)


def layout_tiles(shape: int):
    """(tiles (GRID_H, GRID_W) of FLOOR/WALL/VOID/OUTSIDE, door slots [(col, row)]) for a
    RoomShape, without obstacles or doors. NumPy; precomputed once per shape."""
    import numpy as np
    h, w, cut = LAYOUTS[shape]
    t = np.full((GRID_H, GRID_W), OUTSIDE, np.int32)
    t[:h, :w] = WALL
    t[1:h - 1, 1:w - 1] = FLOOR
    # Door slots: the middle of each 13-tile wall segment (two per side on a 2-wide side).
    cols = [7] if w == 15 else [7, 20]
    rows = [4] if h == 9 else [4, 11]
    doors = ([(c, 0) for c in cols] + [(c, h - 1) for c in cols]
             + [(0, r) for r in rows] + [(w - 1, r) for r in rows])
    if cut:
        top, left = cut[0] == "T", cut[1] == "L"
        rs = slice(0, 7) if top else slice(9, h)
        cs = slice(0, 13) if left else slice(15, w)
        t[rs, cs] = VOID
        wr = 7 if top else 8
        wc = 13 if left else 14
        t[wr, (slice(0, wc + 1) if left else slice(wc, w))] = WALL
        t[(slice(0, wr + 1) if top else slice(wr, h)), wc] = WALL
        # Doors of the cut-out quarter move onto its inner walls.
        moved = []
        for c, r in doors:
            side = c in (0, w - 1)
            if side and c == (0 if left else w - 1) and (r < 7 if top else r > 8):
                moved.append((wc, r))           # a side door of the cut-out quarter
            elif not side and r == (0 if top else h - 1) and (c < 13 if left else c > 14):
                moved.append((c, wr))           # its top or bottom door
            else:
                moved.append((c, r))
        doors = moved
    return t, doors

# Slot counts (SPEC §11.3). Enemies match the observation's K; projectiles can
# exceed M (the observation keeps the most threatening M, like the encoder).
E_MAX = S.K_ENEMIES
P_MAX = 64
T_MAX = 32

# --- player (agent/physics.py, fitted from ~5,700 steps) ---
PLAYER_RAW_PER_WORLD = 1.0 / S.PLAYER_VELOCITY_PER_UPDATE   # game Velocity per world unit/update
OTHER_RAW_PER_WORLD = 1.0 / S.ENTITY_VELOCITY_PER_UPDATE    # NPCs, projectiles, tears
PLAYER_FRICTION = 0.775                # per update
PLAYER_MAX_RAW_VEL_PER_SPEED = 4.2     # steady |Velocity| = 4.2 x MoveSpeed
PLAYER_RADIUS = 10.0
IFRAMES_ON_HIT = 60                    # updates (58-60 seen after hits)

# --- tears ---
TEAR_SPEED_PER_SHOT_SPEED = 10.0       # Velocity along the axis per ShotSpeed
TEAR_INHERIT_PARALLEL = 0.49           # x player Velocity along the axis
TEAR_INHERIT_PERP = 0.96               # x player Velocity across the axis
TEAR_RADIUS = 7.0

# --- enemies ---
ARCH_CHASER, ARCH_FLY, ARCH_SHOOTER, ARCH_HOPPER, ARCH_CHARGER, ARCH_WANDERER = 0, 1, 2, 3, 4, 5
N_ARCH = 6
ARCH_NAMES = ("chaser", "fly", "shooter", "hopper", "charger", "wanderer")
# EntityType reported in raw messages, for replays only (the encoder doesn't encode it):
# Gaper, Attack Fly, Horf, Hopper, Charger, Hive. Wanderers walk the axes like a
# charger that never charges and ignore the player (Hives, Mulligans): the ones left
# far away or around a corner, which the policy has to go and find (rooms r029).
ARCH_ENTITY_TYPE = (10, 18, 12, 29, 23, 22)
NPC_STATE_IDLE, NPC_STATE_MOVE, NPC_STATE_JUMP, NPC_STATE_ATTACK = 3, 4, 6, 8  # NpcState
CHASER_SMOOTH = 0.2                    # velocity blend toward the target per update
FLY_SMOOTH = 0.15
FLY_JITTER = 0.8                       # random part of a fly's target velocity, x speed
CHARGE_MAX = 60                        # updates; a charge ends at a wall first (logged p90 56)
CARDINALS = ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0))

# Guards: when an enemy can't be hurt (raw `vuln` false; tears hit it and vanish).
GUARD_NONE = 0      # always hurtable
GUARD_TIMED = 1     # closed / open on a timer (invulnerable phases of bosses and the like)
GUARD_NEAR = 2      # Host-like: closed until the player comes near, then open (and
                    # shooting) for a while; logged Hosts: 60 updates open, ~120-220 units
GUARD_NEVER = 3     # never hurtable (Stoney, Poky, Death's Head): doesn't count for the
                    # clear and dies with the room, like Death's Head

# Boss moves (sim v1.7; docs/spikes.md "Boss movesets"). A boss acts as its archetype
# (MOVE_BASE) for a while, then winds up (`attacking`, `telegraph` updates) and does one
# move it knows: slam (jump, intangible, land near the player; armed bosses fire a ring
# on landing), dash straight at the player, a burst of volleys standing still, or a
# summon of minions. Logged boss contact hits: 35% just after a jump, 25% in a dash.
MOVE_BASE, MOVE_WINDUP, MOVE_SLAM, MOVE_DASH, MOVE_BURST, MOVE_SUMMON = 0, 1, 2, 3, 4, 5
MOVE_LASER = 6                         # v1.9: a laser at the player, standing still while it lasts
MOVE_STOMP = 7                         # v1.11: a shadow tracks the player, then lands
BOSS_MOVES = (MOVE_SLAM, MOVE_DASH, MOVE_BURST, MOVE_SUMMON, MOVE_LASER,
              MOVE_STOMP)                # bit i of `en_moves`
SLAM_RING_MIN = 6                      # shots in a landing ring at least

# --- lasers (sim v1.9; docs/spikes.md "Lasers and bombs") ---
# Logged enemy lasers (711): 85% thick brimstone (LaserVariant 1, Size 16), 15% thin
# (variant 2, Size 5); 70% exactly on an axis, the rest aimed at the player (median 18
# degrees off it when fired); they run to the wall, over rocks and pits, ending ~18 units
# into the wall tile; 25-40 updates long. The enemy shows an attack state for 10-30
# updates first. 20% of all logged bot hits were lasers (half a heart or a full one).
LZ_MAX = 4
LASER_HALF_THICK, LASER_HALF_THIN = 16.0, 5.0
LASER_VAR_THICK, LASER_VAR_THIN = 1, 2  # raw `var` (LaserVariant THICK_RED, THIN_RED)
LASER_RAY_STEP, LASER_RAY_N = 8.0, 180  # wall search along the beam: up to 1440 units
LASER_OVERSHOOT = 16.0                  # past the first sample inside a wall
LASER_UNSEEN = 1e4                      # `lz_seen` of a beam no observation has shown yet
BEAM_PLAIN, BEAM_FOLLOW, BEAM_SPIN = 0, 1, 2    # what a boss's laser does (v1.21)

# --- bombs ---
# Logged troll bombs (Little Horn's, 404; Bumbino throws butt bombs): dropped near the
# player (median 2.5 tiles), lying still, going off ~30 updates later (some ~60).
# Explosions hurt within the blast radius (schema.BOMB_BLAST_RADIUS), half a heart or a
# full one. Boom Flies (25) explode when they die.
BM_MAX = 4
BOMB_RADIUS = S.BOMB_BLAST_RADIUS
# Arc of a lobbed shot as logged: each update the height changes by the fall speed, which
# keeps 0.9 of itself and gains the acceleration.
LOB_HEIGHT, LOB_ACCEL, LOB_DRAG = -30.0, 1.0, 0.9
BOMB_VARIANT_TROLL = 3                  # raw `var` (replays only)
ENTITY_LITTLE_HORN = 404                # raw bomb `spawner` (replays only)
ENTITY_BOOMFLY = 25                     # raw type (variant 0) of anything that explodes when it
                                        # dies (schema.EXPLODING_ENEMIES)

# Segmented enemies (v1.10). Logged: worms (Larry Jr. 19: 7-9 parts ~26 units apart;
# Pin 62: burrows, 7 parts) whose segments trail the head and hurt on contact; and
# invulnerable parts orbiting a host (Mask around Heart, Eternal Flies) that die with it.
LINK_NONE, LINK_SEGMENT, LINK_ORBIT = 0, 1, 2
SEG_MAX = 8                             # longest chain (rope passes per update)


# Wall-clingers (v1.14; docs/spikes.md "Sim v1.14"). Logged creeps (Wall 240, Rage 241,
# Blind 242): their center is 5 units inside the floor's edge (25 from the wall tile's
# center), on one wall for life; they crawl along it over anything and attack straight
# inward. `en_cling` is the side, or -1.
CLING_TOP, CLING_BOTTOM, CLING_LEFT, CLING_RIGHT = 0, 1, 2, 3
CLING_INWARD = ((0.0, 1.0), (0.0, -1.0), (1.0, 0.0), (-1.0, 0.0))
CLING_OFFSET = 25.0                     # world units from the wall tile's center


# These work on NumPy and JAX arrays alike, so `obs.py` and `raw.py` share the rules.

def vulnerable(guard, open_):
    """Can tears hurt it now? (raw `vuln`; the encoder's `is_invulnerable` is its negation)."""
    return (guard == GUARD_NONE) | (((guard == GUARD_TIMED) | (guard == GUARD_NEAR)) & open_)


def attacking(arch, timer, telegraph, guard, open_, dash, armed, gun_t, move, trig, wind,
              hold):
    """NpcState ATTACK: a shooter's (or an armed walker's or flyer's) last `telegraph`
    updates before a shot (not while its guard is closed), a Host-like guard while open,
    a charger (or a dashing boss) while charging, a boss winding up a move or firing a
    burst. Armed hoppers fire on landing, with no telegraph. A triggered emitter (`trig`)
    while it charges (`wind`) and while its beam lasts (`hold`)."""
    closed = ((guard == GUARD_TIMED) | (guard == GUARD_NEAR)) & ~open_
    busy = move != MOVE_BASE
    gun = armed & (arch != ARCH_HOPPER) & (gun_t <= telegraph) & ~busy
    return ((((arch == ARCH_SHOOTER) & ~trig & (timer <= telegraph) & ~busy) | gun) & ~closed
            | (trig & ((wind > 0) | (hold > 0)))
            | ((guard == GUARD_NEAR) & open_)
            | (dash > 0)
            | (move == MOVE_WINDUP) | (move == MOVE_BURST) | (move == MOVE_LASER)
            | (move == MOVE_STOMP))


def spikes_up(frame, frame0, phase):
    """Are retracting spikes up (hurting) at `frame`, in a room entered at `frame0`?"""
    return (frame - frame0 + phase) % (2 * S.SPIKE_PERIOD) < S.SPIKE_PERIOD


def airborne_ghost(arch, hop_left, ghost):
    """A ghost hopper (or a slamming boss) in the air: intangible, NpcState JUMP.
    Only hoppers and slamming bosses ever have `hop_left` > 0; `arch` is unused."""
    return ghost & (hop_left > 0)


def hop_height(arch, hop_left, hop_dur, hop_height_max, ghost):
    """World units above the floor: a parabola over the hop for ghost hoppers (and
    slamming bosses), else 0."""
    frac = hop_left / (hop_dur + (hop_dur <= 0))
    return airborne_ghost(arch, hop_left, ghost) * 4.0 * hop_height_max * frac * (1.0 - frac)

# --- creep (EffectVariant; measured 2026-12-20 over ~1M logged obs, docs/spikes.md "Creep") ---
# Damaging (red 22, green 23: hurt whenever invincibility allows), slowing (white 25 to
# ~55% speed, black 26 to ~85%), slippery (brown 94: speed unchanged; the sliding is an
# estimate). The encoder shows every kind the same (`is_creep`): the policy learns creep
# as "best avoided", which is right for all three.
CREEP_DAMAGE, CREEP_SLOW, CREEP_SLIP = 0, 1, 2
CREEP_VARIANT = (22, 25, 94)           # raw `var` per kind (replays only)
C_MAX = 32                             # creep slots; a full pool recycles the oldest blob
CREEP_TRAIL_EVERY = 6.0                # updates between a trail enemy's blobs
SLIP_FRICTION = 0.93                   # per update on slippery creep (normal 0.775) [estimate]
PUDDLE_LIFE = 1e6                      # floor puddles last the whole room

# --- enemy projectiles ---
PROJ_LIFE = 120                        # updates; walls usually end them first
SHOTS_MAX = 12                         # most shots in one volley (boss rings; logged p90 up to 18)
PROJ_RADIUS = 5.0                      # Size 5 on 99.7% of logged shots


@dataclass(frozen=True)
class SimConfig:
    """Episode generation and reward. Hashable: pass it as a static jit argument.

    Ranges are (low, high), sampled uniformly per episode or per enemy.
    """

    # Ranges set from 2,150 logged fights in v1.18 (task T7; docs/spikes.md "The sim's ranges
    # against real fights"): tougher bosses, fewer lasers, warnings from 6 updates, 120 s.
    max_steps: int = 1800              # decision steps (120 s, the game evals' limit)
    # Real room-suite fights average 3.4 enemies and 1.3 projectiles on screen per step
    # (docs/spikes.md "first PPO policy in the game"); v1 had 2.2 and 0.2.
    n_enemies: tuple[int, int] = (1, 7)
    arch_probs: tuple[float, ...] = (0.22, 0.16, 0.22, 0.14, 0.18, 0.08)  # ARCH_NAMES order
    rock_density: tuple[float, float] = (0.0, 0.12)
    pit_density: tuple[float, float] = (0.0, 0.05)
    door_prob: float = 0.6
    poop_density: tuple[float, float] = (0.0, 0.06)
    fire_density: tuple[float, float] = (0.0, 0.03)
    spike_density: tuple[float, float] = (0.0, 0.04)
    spawn_min_dist: float = 3.0        # tiles between the player and spawned enemies

    # Player stats (game units). Wide enough to cover the room suite's items.
    hearts: tuple[int, int] = (2, 12)  # red half-hearts
    soul_prob: float = 0.3             # chance of soul hearts on top (taken first by hits)
    soul: tuple[int, int] = (1, 6)     # half-hearts
    speed: tuple[float, float] = (0.75, 1.6)
    fire_delay: tuple[float, float] = (3.0, 16.0)   # MaxFireDelay
    shot_speed: tuple[float, float] = (0.6, 1.8)
    tear_range: tuple[float, float] = (150.0, 450.0)  # world units
    damage: tuple[float, float] = (2.5, 7.0)
    player_radius: tuple[float, float] = (8.0, 12.0)  # hitbox (Size 10 without items)

    # Inputs the sim doesn't model, randomized so the policy learns they don't matter
    # here (they're on every real step: docs/spikes.md "first PPO policy in the game").
    active_prob: float = 0.7           # holds an active item; charge 0..max, max 1..6
    boss_prob: float = 0.08            # per enemy: `is_boss`, with more HP
    boss_hp_mult: tuple[float, float] = (6.0, 24.0)
    # Logged bosses: size p50 13-80 by type (half 20+); 41% of their shots fired while moving.
    boss_radius: tuple[float, float] = (16.0, 36.0)
    boss_armed_prob: float = 0.85      # bosses that aren't shooters carry a gun
    # Who is in a boss room (v1.19, task T16; docs/spikes.md "Boss rooms and spawns"). Up to
    # v1.18 it was any room with a boss in it, with all the others a room has: 6 enemies, where
    # a logged one starts with 1-2. Now a room that rolls a boss gets this many bosses (1, 2)
    # and this many other enemies (0, 1, ...), never more in all than `n_enemies` allows.
    # Both empty: as up to v1.18.
    boss_count_probs: tuple[float, ...] = (0.86, 0.14)
    boss_companion_probs: tuple[float, ...] = (0.62, 0.17, 0.08, 0.04, 0.06, 0.03)
    boss_ring_shots: tuple[int, int] = (6, 12)
    boss_spread_shots: tuple[int, int] = (3, 7)
    # Boss movesets (sim v1.7). Logged bosses (372 fights): idle/move 45% of the time
    # (runs p50 ~30-40 updates), attack states 45% (p50 ~40), airborne 8.5% (p50 14,
    # p90 48 updates), dashing >6 units/update 8% (p50 8, p90 34), minions spawned in
    # 68% of fights; speed and fire rate don't change with HP, so no HP phases.
    boss_move_probs: tuple[float, ...] = (0.5, 0.65, 0.6, 0.45, 0.25, 0.35)  # BOSS_MOVES
                                       # (lasers 0.15 up to v1.20, when they were all alike)
    # Stomps (v1.11). Logged (Lil Blub, Daddy Long Legs, Mom's foot, Satan's foot, Monstro
    # II): collision class 0 in a STOMP/ATTACK state at floor height, near the player
    # (20-50 units) for 8-14 decision steps (p90 36), then tangible in the same state.
    # 23% of the bot's contact hits came out of that shadow phase.
    stomp_shadow: tuple[float, float] = (16.0, 40.0)   # updates as a shadow
    stomp_lock: float = 12.0           # last updates of the shadow: stops tracking
    stomp_speed: float = 4.5           # world units/update while tracking the player
    stomp_land: tuple[float, float] = (10.0, 20.0)     # updates landed, still attacking
    # Patrols (v1.21, task T20; docs/spikes.md "Bosses that patrol a wall"). Logged (The
    # Haunt): most of the last phase in the strip along the wall, touching it, flying from
    # corner to corner at 3-7 units per update (up to 10-15), shooting all the while; whoever
    # stands in the strip is run over. Such a boss keeps to one wall, any of the four, and goes
    # back to it after a slam, a dash or a stomp. 0: none, as up to v1.20.
    boss_patrol_prob: float = 0.2
    boss_patrol_speed: tuple[float, float] = (3.0, 12.0)
    boss_base_time: tuple[float, float] = (20.0, 80.0)    # updates of archetype behavior
    boss_slam_air: tuple[float, float] = (14.0, 48.0)     # updates in the air
    boss_slam_aim_error: tuple[float, float] = (10.0, 60.0)
    boss_slam_range: tuple[float, float] = (200.0, 450.0)
    boss_dash_speed: tuple[float, float] = (6.0, 18.0)
    boss_dash_time: tuple[float, float] = (10.0, 36.0)   # updates; a wall ends it first
    boss_burst_volleys: tuple[int, int] = (2, 5)
    boss_burst_gap: tuple[float, float] = (8.0, 20.0)    # updates between burst volleys
    boss_summon_n: tuple[int, int] = (2, 4)              # minions per summon
    boss_summons: tuple[int, int] = (3, 10)              # minions per boss in all
    minion_hp: tuple[float, float] = (3.0, 10.0)
    minion_radius: tuple[float, float] = (8.0, 13.0)
    minion_fly_prob: float = 0.5                         # flies, else chasers
    champion_prob: float = 0.1         # per enemy: `is_champion`, with more HP
    champion_hp_mult: tuple[float, float] = (1.0, 2.0)
    proj_height: tuple[float, float] = (-50.0, -10.0)  # world units (logged p10-p90)
    proj_fall_speed: tuple[float, float] = (-2.0, 3.0)
    proj_fall_accel_prob: float = 0.25
    proj_fall_accel: tuple[float, float] = (0.0, 1.0)
    # Homing and curving shots (v1.10). Logged: homing shots (SMART flags; The Lamb, Isaac)
    # turn toward the player, p90 ~7 deg/update; curving ones (CURVE_*) turn at a steady
    # 0.7-3 deg/update, orbiting ones (ORBIT_*) 6-20. Mostly bosses'.
    # Procedural volleys (v1.13). Logged boss shots come in sprays, spirals, waves and
    # mixed speeds, not just the three fixed patterns; an `en_proc` enemy draws every
    # volley afresh instead (bosses mostly: 28-37% of boss-room hits were boss shots).
    proc_boss_prob: float = 0.7
    proc_prob: float = 0.15            # of shooters and armed non-bosses
    proc_shape_probs: tuple[float, float, float, float] = (0.3, 0.2, 0.3, 0.2)  # fan, ring,
                                       # spray, stream
    proc_shots: tuple[int, int] = (3, 12)
    proc_arc: tuple[float, float] = (0.4, 2.6)          # radians a fan or spray covers
    proc_aim_off: float = 0.35         # radians, std of the whole volley's rotation off the aim
    proc_speed_var: float = 0.35       # each shot's speed x U(1 - v, 1 + v)
    proc_stream_slow: tuple[float, float] = (0.4, 0.8)  # a stream's slowest shot, x speed
    proc_origin: float = 0.6           # shots start within this x the radius of the center
    proj_curved_prob: float = 0.04
    boss_curved_prob: float = 0.2
    curve_turn: tuple[float, float] = (0.5, 3.0)        # degrees per update, either way
    orbit_turn_prob: float = 0.2                        # of curving shots
    orbit_turn: tuple[float, float] = (5.0, 15.0)
    proj_homing_prob: float = 0.03
    boss_homing_prob: float = 0.25
    homing_turn: tuple[float, float] = (2.0, 8.0)
    # Room layouts (config.LAYOUT_SHAPES order: 1x1, 1x2, 2x1, 2x2, LTL, LTR, LBL, LBR).
    # Real normal rooms are ~84% 1x1 (catalog); big ones get more practice here.
    shape_probs: tuple[float, ...] = (0.45, 0.08, 0.08, 0.11, 0.07, 0.07, 0.07, 0.07)
    shape_narrow_prob: float = 0.05    # a 1x1 layout reports a narrow shape flag (input only)
    extra_enemies_big: tuple[int, int] = (0, 3)   # more enemies in rooms bigger than 1x1
    wanderer_far: float = 6.0          # tiles: wanderers spawn at least this far if they can
    # Room time already elapsed, in updates (real fights run long).
    start_frame: tuple[int, int] = (0, 1800)

    # Enemies.
    chaser_speed: tuple[float, float] = (1.8, 4.5)  # world units per update
    fly_speed: tuple[float, float] = (2.0, 4.3)
    enemy_radius: tuple[float, float] = (8.0, 24.0)
    enemy_hp: tuple[float, float] = (5.0, 35.0)
    shot_period: tuple[float, float] = (30.0, 80.0)  # updates between volleys
    telegraph: tuple[float, float] = (6.0, 18.0)     # updates `attacking` shows before a shot
    proj_speed: tuple[float, float] = (5.5, 10.0)     # up to v1.18: (4.5, 11.5), bosses too
    boss_proj_speed: tuple[float, ...] = (4.5, 12.0)  # v1.19; empty: `proj_speed`
    shot_pattern_probs: tuple[float, float, float] = (0.5, 0.3, 0.2)  # single, spread, ring
    spread_shots: tuple[int, int] = (2, 5)
    spread_angle: tuple[float, float] = (0.15, 0.5)   # radians between neighbors
    ring_shots: tuple[int, int] = (4, 8)
    # Armed movers: chasers, flies, hoppers and chargers that also shoot (logged: 57% of
    # non-boss shots are fired while the shooter moves; v1.5 shooters all stood still).
    # Same volley patterns and period as shooters; hoppers fire when they land.
    armed_prob: float = 0.3
    hop_rest: tuple[float, float] = (8.0, 30.0)       # updates on the ground between hops
    hop_duration: tuple[float, float] = (12.0, 18.0)  # updates per hop
    hop_range: tuple[float, float] = (50.0, 160.0)    # longest hop, world units
    hop_aim_error: tuple[float, float] = (10.0, 60.0) # std of the landing spot around the player
    hop_ghost_prob: float = 0.3                       # share of hoppers intangible in the air
    hop_height: tuple[float, float] = (20.0, 80.0)    # ghost hoppers' peak height, world units
    # Chargers (logged Chargers: wander ~2.5, charge 6.2 when lined up within ~16 units on
    # an axis, until a wall; Famine charges at 18): wander on the axes, then charge.
    charger_speed: tuple[float, float] = (1.5, 3.0)   # wandering, world units per update
    charge_speed: tuple[float, float] = (5.0, 18.0)   # logged charger/2 p90 14, p99 18
    charge_align: tuple[float, float] = (12.0, 30.0)  # how lined up the player must be
    charge_range: tuple[float, float] = (150.0, 400.0)
    charge_rest: tuple[float, float] = (15.0, 45.0)   # updates after a charge before the next
    wander_turn: tuple[float, float] = (30.0, 90.0)   # updates between wander turns
    # Dashers and ambushers (v1.12; docs/sim-history.md "Sim v1.12"). Logged burst movers (Oob,
    # leeches, spiders, Big Spider, Drip, Squirt) pause 7-12 obs, then dash 4-20 obs at
    # 8-25 units/update, aimed at the player in any direction (median 16-29 degrees
    # off). Ambushers (Needle, Mole) hide underground ~half the time (phases 5-11 obs),
    # surface 40-100 units from the player, then attack (a Needle charges straight at 8).
    dasher_prob: float = 0.5           # of non-ambushing chargers: aimed dashes
    dash_speed: tuple[float, float] = (6.0, 20.0)
    dash_time: tuple[float, float] = (8.0, 40.0)      # updates per aimed dash (or a wall)
    dash_aim_error: float = 20.0       # degrees, std of the dash direction around the player
    dash_rest: tuple[float, float] = (12.0, 30.0)     # updates between aimed dashes
    ambush_prob: float = 0.3           # of non-boss chargers
    ambush_hidden: tuple[float, float] = (10.0, 40.0) # updates underground at least
    ambush_wait: float = 80.0          # updates more underground before surfacing anyway
    ambush_emerge: tuple[float, float] = (40.0, 110.0)  # surfaces within this of the player
    ambush_windup: tuple[float, float] = (6.0, 16.0)  # updates still after surfacing
    ambush_up: tuple[float, float] = (30.0, 70.0)     # updates above ground per surfacing
    wanderer_speed: tuple[float, float] = (0.8, 2.2)  # wanderers (Hive-like), world units/update
    # Guards (GUARD_* order). Near guards go to shooters only (Host stands still);
    # a NEAR roll on anything else becomes TIMED. One enemy per room is always killable.
    guard_probs: tuple[float, float, float, float] = (0.8, 0.07, 0.07, 0.06)
    guard_open: tuple[float, float] = (30.0, 90.0)    # updates hurtable
    guard_closed: tuple[float, float] = (40.0, 150.0) # updates closed (NEAR: least closed time)
    guard_trigger: tuple[float, float] = (100.0, 220.0)  # NEAR: player distance that opens it
    # On since v1.18 (task T17; 0 = off): a tear at a closed NEAR guard keeps
    # it shut this many updates more. Logged Hosts within 240 units open at 0.4 per 100
    # updates in the first 12 after a tear was at them, 1.0 from 12 to 34, 1.9 after that.
    guard_tear_hold: float = 12.0
    # Rock corridors (v1.8): a share of 1x1 rooms is a maze of 1-tile corridors (no pits),
    # where each enemy is a Host (stationary shooter, NEAR guard) with corridor_host_prob,
    # spawned far from the player when it can be, so reaching a line of fire takes a path.
    corridor_prob: float = 0.25        # of 1x1 rooms
    corridor_keep: tuple[float, float] = (0.6, 1.0)   # share of maze walls left standing
    corridor_host_prob: float = 0.5

    # Lasers (v1.9). Shooters and armed movers (not bosses: they have the laser move) may
    # fire a laser instead of shots, on the same timer, with a longer telegraph.
    laser_shooter_prob: float = 0.06
    laser_armed_prob: float = 0.04
    laser_time: tuple[float, float] = (20.0, 40.0)       # updates a laser lasts
    laser_telegraph: tuple[float, float] = (10.0, 30.0)  # attack state before it fires
    laser_cardinal_prob: float = 0.5   # per enemy: along the axis nearest the player, else
                                       # straight at him (0.7 up to v1.19)
    # v1.20 (task T22; docs/spikes.md "It Lives' beams"). A beam's line is fixed when its
    # charge starts, as logged, so he can step off it. Up to v1.19 it was aimed at the moment
    # of firing, and an aimed one always hit. Who charges stands still, and armed hoppers,
    # which fire on landing without a charge, get no laser. False: as up to v1.19.
    laser_lock: bool = True
    laser_shown_prob: float = 0.75     # not bosses: a type whose line the observation shows
                                       # (schema.AIMED_EMITTERS, BEAM_EMITTERS); 0: none
    laser_flash_prob: float = 0.5      # aimed beams, not bosses': this short instead
    laser_flash_time: tuple[float, float] = (2.0, 4.0)   # logged Eyes: 2 to 4 updates
    laser_thick_prob: float = 0.85     # thick (half-width 16), else thin (5)
    laser_damage_boss: int = 2         # half-hearts (other lasers: 1)
    # Beams that turn (v1.21, task T19; docs/spikes.md "It Lives' beams"). Logged: a cross of
    # four that stands still for ~10 updates, then spins at a steady 1.5-2 degrees per update,
    # either way, for 54-180 updates; and a single beam that turns after him at 0.2-0.36 for
    # ~50 updates, then stops. Up to v1.20 every beam stayed where it was fired:
    # boss_beam_probs=(1, 0, 0), beam_follow_prob=0, beam_spin_prob=0.
    boss_beam_probs: tuple[float, float, float] = (0.4, 0.3, 0.3)  # per laser move: one that
                                       # stays, one that follows him, a cross that spins
    beam_follow_prob: float = 0.15     # of the other aimed lasers that aren't flashes
    beam_spin_prob: float = 0.15       # of triggered attacks with 2 or 4 beams
    beam_follow_turn: tuple[float, float] = (0.15, 0.6)  # degrees per update at most
    beam_follow_time: tuple[float, float] = (30.0, 60.0) # updates it turns
    beam_follow_life: tuple[float, float] = (40.0, 70.0) # updates it lasts
    beam_spin_turn: tuple[float, float] = (1.0, 3.0)     # degrees per update, either way
    beam_spin_still: tuple[float, float] = (6.0, 14.0)   # updates before it starts
    beam_spin_life: tuple[float, float] = (50.0, 180.0)
    # Bombs (v1.9). Shooters and armed enemies (bosses too) whose volleys are a troll bomb
    # dropped near the player instead; flies that explode when they die.
    bomber_prob: float = 0.08
    bomb_drop_dist: tuple[float, float] = (20.0, 140.0)  # from the player, world units
    bomb_fuse: tuple[float, float] = (28.0, 34.0)        # updates
    bomb_long_fuse_prob: float = 0.2
    bomb_long_fuse: tuple[float, float] = (55.0, 65.0)
    bomb_big_prob: float = 0.3         # a full heart, else half
    explode_prob: float = 0.25         # of non-boss flies (Boom Fly)
    # v1.14: walkers that explode when they die (logged: Kamikaze Leeches, Mullibooms and
    # Ticking Spiders do every time, and cost more hits than Boom Flies).
    explode_walker_prob: float = 0.08  # of non-boss chasers, hoppers and chargers

    # Pit lakes (v1.14): a band of pits across the room, or a strip along one wall. What
    # is on the far side can't be walked to (`path_none`), only shot at over the pits.
    # All the rooms that wall creeps stalled the bot in for minutes looked like this.
    lake_prob: float = 0.12            # of rooms that aren't an L or a corridor maze
    lake_depth: tuple[int, int] = (1, 4)
    lake_strip_prob: float = 0.5       # along a wall, else anywhere across the room
    stranded_prob: float = 0.5         # shooters put on the far side, if there is one

    # Wall-clingers (v1.14), 1 to `clingers` in such a room; in a lake room, mostly on the
    # wall behind the strip. Trackers follow the player along the wall and attack when
    # lined up (Wall Creep, Rage Creep); crawlers wander and attack on a timer (Blind Creep).
    cling_prob: float = 0.12           # of rooms that aren't an L or a corridor maze
    clingers: tuple[int, int] = (1, 3)
    cling_lake_prob: float = 0.6       # a clinger room gets a strip along the clingers' wall
    cling_crawl_prob: float = 0.4
    cling_track_speed: tuple[float, float] = (2.0, 5.0)
    cling_crawl_speed: tuple[float, float] = (0.8, 2.0)
    cling_laser_prob: float = 0.2      # beam instead of shots
    cling_radius: tuple[float, float] = (11.0, 15.0)

    # Triggered emitters (v1.14). Logged Vis, Vis Versa and Death's Head (var 3): lining up
    # (within ~20-30 units of its row or column) starts the attack; the axis is fixed then
    # (the beam went that way in 95-100%), it stands still for 22-30 updates, fires along
    # it (some also backward or all four ways) and stands while the beam lasts. Eyes and
    # Red Ghosts don't wait for that, so the timed lasers above stay.
    trig_prob: float = 0.12            # of non-boss shooters, chasers and wanderers
    trig_laser_prob: float = 0.2       # beam, else shots along the axis
    trig_align: tuple[float, float] = (12.0, 30.0)
    trig_wind: tuple[float, float] = (10.0, 32.0)        # updates charging (beams: 16 up)
    trig_wind_laser_min: float = 16.0
    trig_rest: tuple[float, float] = (4.0, 60.0)         # updates between attacks
    trig_beam_probs: tuple[float, float, float] = (0.75, 0.15, 0.10)   # 1, 2 or 4 beams
    # Segmented enemies (v1.10): up to two worms per room (a walking non-boss enemy's
    # free slots become its body), and one host with orbiters.
    worm_prob: float = 0.08            # per walking non-boss enemy
    worm_segments: tuple[int, int] = (3, 8)
    worm_gap: tuple[float, float] = (18.0, 30.0)        # world units between parts
    worm_burrow_prob: float = 0.3
    burrow_up: tuple[float, float] = (50.0, 120.0)      # updates above ground
    burrow_down: tuple[float, float] = (25.0, 60.0)     # updates underground
    orbit_prob: float = 0.05           # per enemy
    orbiters: tuple[int, int] = (1, 3)
    orbit_radius: tuple[float, float] = (30.0, 60.0)
    orbit_speed: tuple[float, float] = (2.0, 8.0)       # degrees per update

    # Splitting and spawning enemies (v1.19, task T16). In logged normal fights 23% of the
    # enemies turn up after the start: 38% of those where one had just died, 23% beside a
    # living one. In a share of rooms, each non-boss enemy that can be killed may leave
    # children when it dies; any non-boss one may put out more while it lives. Children are
    # flies or chasers (`minion_*`) that do neither; with no free slot they are skipped.
    split_room_prob: float = 0.25      # rooms with splitters (0: none)
    split_prob: float = 0.5            # per non-boss enemy of such a room
    split_children_probs: tuple[float, ...] = (0.35, 0.5, 0.07, 0.08)   # 1, 2, ... children
    split_hp: tuple[float, float] = (0.2, 0.55)   # each child's HP, x the parent's
    spawner_prob: float = 0.07         # per non-boss enemy (0: none)
    spawn_total: tuple[int, int] = (2, 8)             # children in all
    spawn_batch: tuple[int, int] = (1, 1)             # at a time
    spawn_period: tuple[float, float] = (45.0, 200.0)  # updates before each

    # Creep. Logged: on screen in 4.3% of steps, median 10 blobs (trails); by blob count
    # 64% damaging, 20% slowing, 16% slippery; blob size (radius) red ~9, others 16-40;
    # p90 life ~90-110 updates.
    creep_enemy_prob: float = 0.25     # walking enemies that leave a creep trail
    creep_kind_probs: tuple[float, float, float] = (0.6, 0.25, 0.15)  # damage, slow, slip
    creep_trail_radius: tuple[float, float] = (9.0, 30.0)
    creep_life: tuple[float, float] = (40.0, 120.0)   # updates per trail blob
    puddle_prob: float = 0.15          # rooms that start with puddles on the floor
    puddles: tuple[int, int] = (1, 4)
    puddle_radius: tuple[float, float] = (20.0, 48.0)
    creep_slow: tuple[float, float] = (0.5, 0.85)     # top-speed multiplier on slowing creep

    # Retracting spikes (v1.15), for the v8 `spikes_*` channels. All tiles flip together, or in
    # a wave across the room (docs/spikes.md "On/off spikes").
    spike_cycle_prob: float = 0.05     # of rooms: their spikes retract, with more of them
    spike_cycle_density: tuple[float, float] = (0.03, 0.15)
    spike_wave_prob: float = 0.3

    # Lobbed shots that explode where they come down (task T15: Gurgle, Roundy, some of Pin's
    # and Boils'), on since v1.18 (0 = off). Share of shooters and armed
    # enemies, and of bosses that shoot, whose shots are single lobbed ones. Logged (1,048
    # shots): 25 / 29 / 39 updates in the air, speed 2.9 / 4.7 / 7.0, thrown at the player,
    # over his head; the blast reaches as far as a troll bomb's and costs half a heart.
    lob_prob: float = 0.1
    boss_lob_prob: float = 0.15
    lob_time: tuple[float, float] = (24.0, 40.0)      # updates in the air
    lob_speed: tuple[float, float] = (3.0, 7.0)
    # Explosive tears (v1.15; Ipecac, Dr. Fetus): shots explode where they end, and hurt the
    # player within the blast radius. [estimate: a full heart; no splash on enemies]
    explosive_prob: float = 0.03       # of runs
    explosive_damage: int = 2          # half-hearts

    # Room sequences (task T2): an episode is a run of rooms. Clearing one that isn't the last
    # puts the same player (health, stats, active item) in the next, and only death, a room's
    # time limit or the last clear ends the episode. (1, 1): one room, as before v1.15.
    seq_rooms: tuple[int, int] = (1, 1)
    # Health found between fights. Logged (v22, 53 full runs): after 14% of fights he starts
    # the next one with more, a median 2 half hearts (p90 4).
    seq_heal_prob: float = 0.14
    seq_heal: tuple[int, int] = (1, 4)

    # Reward (SPEC §13.2). Damage: 0.01 per point with the room's HP scaled to 100,
    # so dealing all of it is worth `reward_damage` in total.
    reward_hit: float = -1.0
    reward_damage: float = 1.0
    reward_clear: float = 1.0
    reward_time: float = -0.001
    reward_death: float = -5.0
    # Per tear absorbed by an enemy that can't be hurt (a closed guard, an unkillable one):
    # a nudge to hold fire or switch targets. A landed tear earns ~0.05-0.1 (its share of
    # the room's HP); a miss costs nothing; ~60 wasted tears (10 s of firing) cost 0.6 hits.
    reward_blocked: float = -0.01
    # Progress (v1.9): per tile the walking path to the nearest enemy (the `path_*` input)
    # gets shorter, counted only beyond `progress_near` tiles and up to `progress_far`
    # (a potential, so no gain from pacing), and not on steps an enemy appears or dies.
    reward_progress: float = 0.01
    progress_near: float = 3.0
    progress_far: float = 23.0
    # Per tear fired with no enemy anywhere near its lane (within the tear's range plus
    # two tiles, the enemy's radius + the tear's + `aim_lane_slack` to the side): random
    # firing when stuck. Shots that miss a real target cost nothing.
    reward_aimless: float = -0.005
    aim_lane_slack: float = 20.0
    # Standoffs (v1.17, task T14): per step once nothing has been hurt for `standoff_after`
    # steps (5 s), so keeping away for good costs about one hit at gamma 0.99 (it was 0.1).
    # The clock stops while no enemy could be hurt whatever he did (`env.engageable`), and
    # runs next to a closed Host that opens when he comes near.
    reward_standoff: float = -0.01
    standoff_after: int = 75
