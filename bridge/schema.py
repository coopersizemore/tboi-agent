"""Single source of truth for the observation and action layout (SPEC §7).

The real-game encoder (bridge/encode.py) and the JAX simulator (sim/) both build
arrays exactly as described here. Any change bumps SCHEMA_VERSION and updates
the golden tests (tests/golden/).

Pure Python on purpose: no NumPy or JAX import, so both the `windows` and the
`train` environments can import it.

Units: positions are in tiles (1 tile = 40 world units) relative to the player,
x to the right and y down (screen axes). Velocities are tiles per game update.
A game update moves the player by 2 x its `Velocity` (M2) but NPCs, projectiles and
tears by 1 x `Velocity` (measured 2026-12-19), so the encoder scales the player's by
PLAYER_VELOCITY_PER_UPDATE and everything else by ENTITY_VELOCITY_PER_UPDATE (v6;
v5 and earlier scaled everything by 2).
"""

SCHEMA_VERSION = 7
# The raw message (mod/extract.lua) is the same since v6: v7 only adds encoder-side
# features. The bridge accepts a mod that reports any of these.
MOD_SCHEMA_OK = (6, 7)

DEFAULT_PORT = 8123
DECISION_INTERVAL = 2  # game updates per decision step [DEFAULT]
TILE = 40.0            # world units per tile (spike 6)
PLAYER_VELOCITY_PER_UPDATE = 2.0  # world units the player moves per update per unit of Velocity
ENTITY_VELOCITY_PER_UPDATE = 1.0  # same for NPCs, projectiles and tears

# --------------------------------------------------------------------------- actions (§7.2)

# Index order is part of the schema: mod/input.lua (MOVE_DIRS / SHOOT_DIRS) uses it too.
MOVE = ("none", "N", "NE", "E", "SE", "S", "SW", "W", "NW")
SHOOT = ("none", "N", "E", "S", "W")
USE_ACTIVE = ("no", "yes")  # masked to "no" until M6

N_MOVE = len(MOVE)
N_SHOOT = len(SHOOT)
N_USE_ACTIVE = len(USE_ACTIVE)

# Unit direction (dx, dy) per move index, screen axes (y down). Diagonals are
# not normalized here; the game decides diagonal speed.
MOVE_VEC = ((0, 0), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
SHOOT_VEC = ((0, 0), (0, -1), (1, 0), (0, 1), (-1, 0))

# Bit order of the human-input bitmask `obs.human`: bit i = ButtonAction i.
INPUT_BITS = (
    "LEFT", "RIGHT", "UP", "DOWN",
    "SHOOTLEFT", "SHOOTRIGHT", "SHOOTUP", "SHOOTDOWN",
)


def input_bits_to_action(bits: int) -> tuple[int, int]:
    """Map a human-input bitmask to (move, shoot) head indices.

    Opposite directions pressed together cancel out. For shooting, when two
    directions are held the game fires only one; until we know which, this
    picks a fixed priority (up, down, left, right) [VERIFY in record mode].
    """
    left, right = bool(bits & 1), bool(bits & 2)
    up, down = bool(bits & 4), bool(bits & 8)
    move = MOVE_VEC.index((int(right) - int(left), int(down) - int(up)))

    if bits & 64:
        shoot = SHOOT.index("N")
    elif bits & 128:
        shoot = SHOOT.index("S")
    elif bits & 16:
        shoot = SHOOT.index("W")
    elif bits & 32:
        shoot = SHOOT.index("E")
    else:
        shoot = 0
    return move, shoot


# --------------------------------------------------------------------------- observation (§7.1)

ROOM_SHAPES = ("1x1", "IH", "IV", "1x2", "IIV", "2x1", "IIH", "2x2", "LTL", "LTR", "LBL", "LBR")
# RoomShape enum values 1..12 map to indices 0..11.

PLAYER_FEATURES = (
    "vx", "vy",
    "tile_dx", "tile_dy",                        # player position within its tile, [-0.5, 0.5]
    "red", "max_red", "soul", "black", "bone",   # half-hearts / HEART_SCALE (bone: hearts)
    "iframes",                                   # damage cooldown / IFRAME_SCALE
    "speed", "fire_delay", "shot_speed", "range", "damage",
    "can_fly",
    "weapon_normal", "weapon_charge", "charge_level",
    "has_active", "active_charge",               # active_charge: fraction of max
    *(f"prev_move_{m}" for m in MOVE),
    *(f"prev_shoot_{s}" for s in SHOOT),
    # v5
    "radius",                                    # hitbox radius, tiles
    "fire_cooldown",                             # updates until the next tear / FIRE_DELAY_SCALE
    "spectral", "piercing", "homing_tears",      # tear flags that change line of fire
    # v7: the walking path to the nearest enemy (bridge/pathing.py), so the policy can
    # find enemies behind rocks or out of its tile window without remembering anything.
    "path_dx", "path_dy",       # first step of the shortest path (unit vector, 8 directions)
    "path_dist",                # its length in tiles / PATH_DIST_SCALE, clipped to 1
    "path_none",                # 1: no enemy reachable on foot (or none left)
)
# Features appended per schema version, for policies trained on an earlier one:
# agent.policy_net.load gives them zero weights, which computes exactly what the old
# policy did, and training can carry on from there.
PLAYER_FEATURES_ADDED = {7: ("path_dx", "path_dy", "path_dist", "path_none")}


def policy_loadable(version: int | None) -> bool:
    """A policy trained on `version` loads here (as is, or upgraded past appended features)."""
    if version is None or version > SCHEMA_VERSION:
        return False
    return all(v in PLAYER_FEATURES_ADDED for v in range(version + 1, SCHEMA_VERSION + 1))

K_ENEMIES = 16
ENEMY_FEATURES = (
    "dx", "dy", "vx", "vy", "radius",
    "hp_frac", "is_boss", "is_flying", "is_invulnerable",
    "is_intangible",                            # EntityCollisionClass 0: burrowed, submerged, ...
    # v5
    "attacking",          # NpcState STOMP or ATTACK..ATTACK5: starts ~0.3 s before most shots
    "jumping",            # NpcState JUMP
    "height",             # tiles above the floor (-PositionOffset.Y), clipped to HEIGHT_CLIP
    "is_champion",
    "explodes_on_death",  # EXPLODING_ENEMIES below
)

M_PROJECTILES = 32
PROJECTILE_FEATURES = (
    "dx", "dy", "vx", "vy", "radius",
    "height", "fall_speed",                     # height in tiles (negative = above ground)
    "tca",                                      # time to closest approach / TCA_HORIZON, in [0,1]
    "dca",                                      # distance at closest approach, tiles
    # v5
    "fall_accel",                               # tiles per update^2
    "homing",                                   # ProjectileFlags SMART / SMART_PERFECT
    "explodes",                                 # EXPLODE or a BURST* flag
    "curved",             # path isn't straight (curving, orbit, wiggle): tca/dca are rough
)

H_HAZARDS = 8
HAZARD_FEATURES = (
    "is_creep", "is_laser", "is_bomb",
    "dx", "dy",                                 # creep/bomb: center; laser: start point
    "cos", "sin", "length",                     # laser direction and length (tiles); 0 otherwise
    "radius",            # creep radius / laser half-width / bomb blast radius, in tiles
    "age",               # bomb: frames since spawned / BOMB_AGE_SCALE; 0 otherwise
    # v5 (appended so the type flags above keep their positions)
    "is_effect",         # damaging/telegraph effect (explosion, shockwave, landing target, ...):
                         # center and radius (Size) only
)

WINDOW_W, WINDOW_H = 15, 9                      # egocentric tile window (a 1x1 room incl. walls)
TILE_CHANNELS = (
    "wall",          # wall or outside the room
    "rock",          # solid obstacle that tears don't clear (rocks, blocks, statues, key blocks)
    "shootable",     # poop, TNT, fireplaces
    "pit",
    "spikes",
    "door_open",
    "door_closed",
    "plate",         # unpressed pressure plate
)

ROOM_FEATURES = (
    *(f"shape_{s}" for s in ROOM_SHAPES),
    "is_clear", "ambush_active",
    "time_in_room",                             # room frames / ROOM_TIME_SCALE, clipped to 1
)

# Normalization constants (raw value / scale).
HEART_SCALE = 24.0        # half-hearts: 12 full hearts
IFRAME_SCALE = 60.0       # game updates
SPEED_SCALE = 2.0
FIRE_DELAY_SCALE = 30.0
SHOT_SPEED_SCALE = 2.0
RANGE_SCALE = 10.0        # tiles
DAMAGE_SCALE = 10.0
ROOM_TIME_SCALE = 1800.0  # 60 s
TCA_HORIZON = 30.0        # game updates
BOMB_BLAST_RADIUS = 75.0  # world units at RadiusMultiplier 1 [DEFAULT] [VERIFY from damage events]
BOMB_AGE_SCALE = 90.0     # game updates; vanilla can't read the fuse, so the policy learns from age
THREAT_DCA = 2.0          # tiles: projectiles passing closer than this sort first
HEIGHT_CLIP = 4.0         # tiles: enemy height above the floor is clipped here
PATH_DIST_SCALE = 20.0    # tiles
PATH_ITERS = 64           # relaxation passes: longer paths read as unreachable

# --- v5 raw-field interpretation (values from the game's enums.lua) ---
NPC_STATE_JUMP = 6
NPC_STATES_ATTACKING = (7, 8, 9, 10, 11, 12)   # STOMP, ATTACK..ATTACK5

# EntityFlag bits: charmed/friendly NPCs don't hurt the player and are left out of `enemies`.
ENTITY_FLAG_CHARM = 1 << 8
ENTITY_FLAG_FRIENDLY = 1 << 29

# ProjectileFlags bits.
PROJ_CANT_HIT_PLAYER = 1 << 31                 # left out of `projectiles`
PROJ_HOMING = (1 << 0) | (1 << 48)             # SMART, SMART_PERFECT
# EXPLODE, BURST, BURST3, BURST8, BURSTSPLIT
PROJ_EXPLODES = (1 << 1) | (1 << 16) | (1 << 29) | (1 << 38) | (1 << 49)
# WIGGLE, BOOMERANG, ORBIT_CW/CCW, CURVE_LEFT/RIGHT, TURN_HORIZONTAL, SINE_VELOCITY,
# MEGA_WIGGLE, SAWTOOTH_WIGGLE, WIGGLE_ROTGUT, ORBIT_PARENT
PROJ_CURVED = ((1 << 5) | (1 << 6) | (1 << 11) | (1 << 12) | (1 << 18) | (1 << 19) | (1 << 20)
               | (1 << 21) | (1 << 22) | (1 << 23) | (1 << 50) | (1 << 56))

# EntityType values whose death explosion hurts the player (isaac-game-knowledge):
# (type, variant) pairs, measured 2026-12-22 as the share of logged deaths with an explosion
# effect on the spot (docs/spikes.md "Sim v1.14"). Not in it: Boom Fly variants 1 (2/38) and
# 3 (1/6), Black Bony (227.1, 2/21), Mulligan (16.0, 17%). Extend from logs, not the wiki.
EXPLODING_ENEMIES = (
    (25, 0), (25, 2),      # Boom Fly and its variant 2: 107/109, 34/34
    (55, 1), (55, 2),      # Leech variants (Kamikaze, Holy): 55/55, 15/15
    (16, 2),               # Mulliboom: 40/40
    (250, 0),              # Ticking Spider: 56/56
)

# Charge weapons (SPEC §8), WeaponType enum values from enums.lua.
CHARGE_WEAPON_TYPES = (2, 4, 7, 9, 13)  # BRIMSTONE, KNIFE, MONSTROS_LUNGS, TECH_X, SPIRIT_SWORD

# Field name -> (shape, dtype). The full observation is a dict of these arrays.
OBS_SPEC: dict[str, tuple[tuple[int, ...], str]] = {
    "player": ((len(PLAYER_FEATURES),), "float32"),
    "enemies": ((K_ENEMIES, len(ENEMY_FEATURES)), "float32"),
    "enemies_mask": ((K_ENEMIES,), "bool"),
    "projectiles": ((M_PROJECTILES, len(PROJECTILE_FEATURES)), "float32"),
    "projectiles_mask": ((M_PROJECTILES,), "bool"),
    "hazards": ((H_HAZARDS, len(HAZARD_FEATURES)), "float32"),
    "hazards_mask": ((H_HAZARDS,), "bool"),
    "tiles": ((WINDOW_H, WINDOW_W, len(TILE_CHANNELS)), "float32"),
    "room": ((len(ROOM_FEATURES),), "float32"),
    "active_item": ((), "int32"),               # raw CollectibleType id, for an embedding
}

# Per-step action arrays stored next to observations in demo logs.
ACTION_SPEC: dict[str, tuple[tuple[int, ...], str]] = {
    "move": ((), "int8"),
    "shoot": ((), "int8"),
    "use_active": ((), "int8"),
}


def feature_index(features: tuple[str, ...], name: str) -> int:
    return features.index(name)
