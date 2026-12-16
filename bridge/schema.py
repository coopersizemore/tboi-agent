"""Single source of truth for the observation and action layout (SPEC §7).

M0 stub: only the protocol version and the action heads exist so far. The
observation layout arrives in M1, together with golden tests. Any change here
bumps SCHEMA_VERSION.

Must import cleanly in both the `windows` and `train` dependency groups:
keep it free of JAX and of anything Windows-specific.
"""

SCHEMA_VERSION = 0

DEFAULT_PORT = 8123
DECISION_INTERVAL = 2  # game updates per decision step [DEFAULT]

# Action heads (SPEC §7.2). Index order is part of the schema: the Lua mod
# (mod/main.lua, MOVE_DIRS / SHOOT_DIRS) uses the same order.
MOVE = ("none", "N", "NE", "E", "SE", "S", "SW", "W", "NW")
SHOOT = ("none", "N", "E", "S", "W")
USE_ACTIVE = ("no", "yes")  # masked to "no" until M6

N_MOVE = len(MOVE)
N_SHOOT = len(SHOOT)
N_USE_ACTIVE = len(USE_ACTIVE)

# Bit order of the human-input bitmasks in `obs` messages: bit i is
# ButtonAction i, for ACTION_LEFT(0) .. ACTION_SHOOTDOWN(7) (enums.lua).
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
    dx = int(right) - int(left)
    dy = int(down) - int(up)  # screen y grows downward
    move = _DIR_TO_MOVE[(dx, dy)]

    s_left, s_right = bool(bits & 16), bool(bits & 32)
    s_up, s_down = bool(bits & 64), bool(bits & 128)
    if s_up:
        shoot = SHOOT.index("N")
    elif s_down:
        shoot = SHOOT.index("S")
    elif s_left:
        shoot = SHOOT.index("W")
    elif s_right:
        shoot = SHOOT.index("E")
    else:
        shoot = 0
    return move, shoot


_DIR_TO_MOVE = {
    (0, 0): 0,
    (0, -1): 1,
    (1, -1): 2,
    (1, 0): 3,
    (1, 1): 4,
    (0, 1): 5,
    (-1, 1): 6,
    (-1, 0): 7,
    (-1, -1): 8,
}
