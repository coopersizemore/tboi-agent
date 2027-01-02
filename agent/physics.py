"""Approximate player movement, fitted to M1 recordings (SPEC §11.5, §11.7).

Measured from 5,700 steps of keyboard play at speed stats 1.0 and 1.2:
- An entity moves 2 x Velocity world units per game update.
- Holding a direction, |Velocity| settles near 4.2 x MoveSpeed.
- Releasing, |Velocity| decays by about 0.775 per update (0.6 per 2 updates).
The same model is a starting point for the JAX sim; calibrate it properly in M4.
"""

from __future__ import annotations

import math

from bridge import schema as S

VEL_TO_DISP = S.PLAYER_VELOCITY_PER_UPDATE   # world units per update per unit of Velocity
MAX_VEL_PER_SPEED = 4.2
FRICTION = 0.775                      # per update


def move_dir(move: int) -> tuple[float, float]:
    dx, dy = S.MOVE_VEC[move]
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n else (0.0, 0.0)


def predict(x: float, y: float, vx: float, vy: float, move: int, speed: float,
            updates: int) -> list[tuple[float, float]]:
    """Player positions after each of the next `updates` game updates, holding `move`."""
    ux, uy = move_dir(move)
    accel = MAX_VEL_PER_SPEED * max(speed, 0.1) * (1 - FRICTION)
    out = []
    for _ in range(updates):
        vx = vx * FRICTION + ux * accel
        vy = vy * FRICTION + uy * accel
        x += vx * VEL_TO_DISP
        y += vy * VEL_TO_DISP
        out.append((x, y))
    return out


def glide(x: float, y: float, vx: float, vy: float, move: int, speed: float,
          updates: int = 1) -> tuple[float, float, float, float]:
    """(x, y, vx, vy) after holding `move` for `updates`. Like `predict`, but each update he moves
    by the mean of the old and the new velocity: on 90,000 logged decisions `predict` stops him
    1.7 units too early after letting go at speed 1, and 5 when he turns round at speed 1.5
    (0.5 and 1.6 here). `predict` stays as it is for the scripted fighter, a frozen baseline."""
    ux, uy = move_dir(move)
    accel = MAX_VEL_PER_SPEED * max(speed, 0.1) * (1 - FRICTION)
    for _ in range(updates):
        nx, ny = vx * FRICTION + ux * accel, vy * FRICTION + uy * accel
        x, y = x + (vx + nx) / 2 * VEL_TO_DISP, y + (vy + ny) / 2 * VEL_TO_DISP
        vx, vy = nx, ny
    return x, y, vx, vy


def step_disp(vx: float, vy: float, updates: float) -> tuple[float, float]:
    """Displacement of a constant-velocity entity over `updates` game updates.

    Uses the player's 2 x Velocity for every entity. NPCs and projectiles really move
    1 x Velocity (schema v6), so the scripted fighter sees threats arrive about twice
    as fast as they do. Kept as is: its dodging is the frozen M2 baseline (SPEC §16 M3).
    """
    return vx * VEL_TO_DISP * updates, vy * VEL_TO_DISP * updates
