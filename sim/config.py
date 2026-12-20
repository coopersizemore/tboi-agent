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

# Tile codes of State.tiles.
FLOOR, WALL, ROCK, PIT, DOOR, POOP, FIRE, SPIKES = 0, 1, 2, 3, 4, 5, 6, 7
# Poop takes 4 tear hits (grid State 0 -> 250 -> 500 -> 750 -> 1000 = gone, collision 0);
# fireplaces have 5 HP and lose tear damage (all variants in the logs). Both block
# walkers, tears and shots until destroyed. Fires burn on contact (half a heart),
# spikes cost a full heart (DAMAGE_SPIKES, amount 2) while stood on.
POOP_HITS = 4.0
FIRE_HP = 5.0
SPIKE_DAMAGE = 2
FIRE_DAMAGE = 1
# Door positions (col, row) in the wall ring: top, left, right, bottom. Doors are
# closed during combat, so they are solid and encode as `door_closed`.
DOOR_TILES = ((7, 0), (0, 4), (14, 4), (7, 8))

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
ARCH_CHASER, ARCH_FLY, ARCH_SHOOTER, ARCH_HOPPER, ARCH_CHARGER = 0, 1, 2, 3, 4
N_ARCH = 5
ARCH_NAMES = ("chaser", "fly", "shooter", "hopper", "charger")
# EntityType reported in raw messages, for replays only (the encoder doesn't encode it):
# Gaper, Attack Fly, Horf, Hopper, Charger.
ARCH_ENTITY_TYPE = (10, 18, 12, 29, 23)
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


# These work on NumPy and JAX arrays alike, so `obs.py` and `raw.py` share the rules.

def vulnerable(guard, open_):
    """Can tears hurt it now? (raw `vuln`; the encoder's `is_invulnerable` is its negation)."""
    return (guard == GUARD_NONE) | (((guard == GUARD_TIMED) | (guard == GUARD_NEAR)) & open_)


def attacking(arch, timer, telegraph, guard, open_, dash):
    """NpcState ATTACK: a shooter's last `telegraph` updates before a shot (not while its
    guard is closed), a Host-like guard while open, a charger while charging."""
    closed = ((guard == GUARD_TIMED) | (guard == GUARD_NEAR)) & ~open_
    return (((arch == ARCH_SHOOTER) & (timer <= telegraph) & ~closed)
            | ((guard == GUARD_NEAR) & open_)
            | ((arch == ARCH_CHARGER) & (dash > 0)))


def airborne_ghost(arch, hop_left, ghost):
    """A ghost hopper in the air: intangible, NpcState JUMP."""
    return (arch == ARCH_HOPPER) & ghost & (hop_left > 0)


def hop_height(arch, hop_left, hop_dur, hop_height_max, ghost):
    """World units above the floor: a parabola over the hop for ghost hoppers, else 0."""
    frac = hop_left / (hop_dur + (hop_dur <= 0))
    return airborne_ghost(arch, hop_left, ghost) * 4.0 * hop_height_max * frac * (1.0 - frac)

# --- enemy projectiles ---
PROJ_LIFE = 120                        # updates; walls usually end them first
SHOTS_MAX = 8                          # most shots in one volley (ring)
PROJ_RADIUS = 5.0                      # Size 5 on 99.7% of logged shots


@dataclass(frozen=True)
class SimConfig:
    """Episode generation and reward. Hashable: pass it as a static jit argument.

    Ranges are (low, high), sampled uniformly per episode or per enemy.
    """

    max_steps: int = 600               # decision steps (40 s) before truncation
    # Real room-suite fights average 3.4 enemies and 1.3 projectiles on screen per step
    # (docs/spikes.md "first PPO policy in the game"); v1 had 2.2 and 0.2.
    n_enemies: tuple[int, int] = (1, 7)
    arch_probs: tuple[float, ...] = (0.3, 0.17, 0.23, 0.15, 0.15)  # ARCH_NAMES order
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
    damage: tuple[float, float] = (2.0, 10.0)
    player_radius: tuple[float, float] = (8.0, 12.0)  # hitbox (Size 10 without items)

    # Inputs the sim doesn't model, randomized so the policy learns they don't matter
    # here (they're on every real step: docs/spikes.md "first PPO policy in the game").
    active_prob: float = 0.7           # holds an active item; charge 0..max, max 1..6
    boss_prob: float = 0.08            # per enemy: `is_boss`, with more HP
    boss_hp_mult: tuple[float, float] = (3.0, 8.0)
    champion_prob: float = 0.1         # per enemy: `is_champion`, with more HP
    champion_hp_mult: tuple[float, float] = (1.0, 2.0)
    proj_height: tuple[float, float] = (-50.0, -10.0)  # world units (logged p10-p90)
    proj_fall_speed: tuple[float, float] = (-2.0, 3.0)
    proj_fall_accel_prob: float = 0.25
    proj_fall_accel: tuple[float, float] = (0.0, 1.0)
    proj_curved_prob: float = 0.15     # flag only: sim shots still fly straight
    shape_other_prob: float = 0.3      # report another room shape (layout stays 1x1)
    # Room time already elapsed, in updates (real fights run long).
    start_frame: tuple[int, int] = (0, 1800)

    # Enemies.
    chaser_speed: tuple[float, float] = (1.8, 4.5)  # world units per update
    fly_speed: tuple[float, float] = (2.0, 4.3)
    enemy_radius: tuple[float, float] = (8.0, 24.0)
    enemy_hp: tuple[float, float] = (5.0, 25.0)
    shot_period: tuple[float, float] = (30.0, 80.0)  # updates between volleys
    telegraph: tuple[float, float] = (10.0, 16.0)    # updates `attacking` shows before a shot
    proj_speed: tuple[float, float] = (5.0, 10.0)
    shot_pattern_probs: tuple[float, float, float] = (0.5, 0.3, 0.2)  # single, spread, ring
    spread_shots: tuple[int, int] = (2, 5)
    spread_angle: tuple[float, float] = (0.15, 0.5)   # radians between neighbors
    ring_shots: tuple[int, int] = (4, 8)
    hop_rest: tuple[float, float] = (8.0, 30.0)       # updates on the ground between hops
    hop_duration: tuple[float, float] = (12.0, 18.0)  # updates per hop
    hop_range: tuple[float, float] = (50.0, 160.0)    # longest hop, world units
    hop_aim_error: tuple[float, float] = (10.0, 60.0) # std of the landing spot around the player
    hop_ghost_prob: float = 0.3                       # share of hoppers intangible in the air
    hop_height: tuple[float, float] = (20.0, 80.0)    # ghost hoppers' peak height, world units
    # Chargers (logged Chargers: wander ~2.5, charge 6.2 when lined up within ~16 units on
    # an axis, until a wall; Famine charges at 18): wander on the axes, then charge.
    charger_speed: tuple[float, float] = (1.5, 3.0)   # wandering, world units per update
    charge_speed: tuple[float, float] = (5.0, 14.0)
    charge_align: tuple[float, float] = (12.0, 30.0)  # how lined up the player must be
    charge_range: tuple[float, float] = (150.0, 400.0)
    charge_rest: tuple[float, float] = (15.0, 45.0)   # updates after a charge before the next
    wander_turn: tuple[float, float] = (30.0, 90.0)   # updates between wander turns
    # Guards (GUARD_* order). Near guards go to shooters only (Host stands still);
    # a NEAR roll on anything else becomes TIMED. One enemy per room is always killable.
    guard_probs: tuple[float, float, float, float] = (0.8, 0.07, 0.07, 0.06)
    guard_open: tuple[float, float] = (30.0, 90.0)    # updates hurtable
    guard_closed: tuple[float, float] = (40.0, 150.0) # updates closed (NEAR: least closed time)
    guard_trigger: tuple[float, float] = (100.0, 220.0)  # NEAR: player distance that opens it

    # Reward (SPEC §13.2). Damage: 0.01 per point with the room's HP scaled to 100,
    # so dealing all of it is worth `reward_damage` in total.
    reward_hit: float = -1.0
    reward_damage: float = 1.0
    reward_clear: float = 1.0
    reward_time: float = -0.001
    reward_death: float = -5.0
