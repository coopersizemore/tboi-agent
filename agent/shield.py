"""Dodge shield (prototype): veto moves that run into a predicted hit.

Before each action, the next `horizon` game updates are simulated for:
- Isaac holding each of the 9 moves (agent.physics: fitted acceleration and friction),
  clamped to the room's interior;
- every projectile on screen, in a straight line at its observed velocity (projectiles
  move 1 x Velocity per update, schema v6). Homing and curving shots are predicted
  straight, so they are only caught when close;
- every active laser, as a fixed segment for its remaining `timeout` updates;
- optionally, every tangible enemy at its observed velocity (contact).

A move "collides" at the first update where Isaac's centre comes within
`player.size + thing.size + margin` of a threat (Entity.Size is a collision radius).
`choose` keeps the policy's move when it is safe, and otherwise picks the safe move
closest in direction to it (the latest-colliding move when none is safe).

It knows nothing about any enemy type or pattern: only what the observation already
holds. It can't foresee shots that haven't been fired, lasers still charging, or an
enemy's change of direction.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from agent import physics
from bridge import schema as S

TILE = 40.0
NO_HIT = 1 << 30
_DIRS = np.array([physics.move_dir(m) for m in range(S.N_MOVE)], dtype=np.float64)


@dataclass
class ShieldConfig:
    horizon: int = 12               # game updates to look ahead (2 per decision step)
    margin: float = 2.0             # extra world units around every collision radius
    lasers: bool = True
    contact: bool = False           # enemies' bodies (linear motion) as well as shots
    contact_min_speed: float = 0.0  # only enemies at least this fast (world units/update)
    commit: int = 2                 # >0: a move is safe if, after holding it this many updates,
                                    # some follow-up move avoids every threat (escape check);
                                    # 0: safe only if holding it the whole horizon is


DEFAULT = ShieldConfig()


def _bounds(pl: dict, room: dict) -> tuple[float, float, float, float]:
    """Where Isaac's centre can be: the room's interior, from the grid's tile 0 (`g0`,
    the centre of the top-left wall tile; the sim's `tl_x`/`tl_y` differ from the game's,
    `g0` means the same in both), less his radius."""
    r = float(pl.get("size", 10.0))
    gx = float(room.get("g0_x", float(room.get("tl_x", 60.0)) - TILE / 2))
    gy = float(room.get("g0_y", float(room.get("tl_y", 140.0)) - TILE / 2))
    w, h = int(room.get("w", 15)), int(room.get("h", 9))
    x0, y0 = gx + TILE / 2 + r, gy + TILE / 2 + r
    x1, y1 = gx + (w - 1) * TILE - TILE / 2 - r, gy + (h - 1) * TILE - TILE / 2 - r
    return x0, y0, max(x0, x1), max(y0, y1)


def _solids(room: dict) -> tuple[np.ndarray, float, float] | None:
    """(h, w) bool mask of tiles that stop Isaac (GridCollisionClass PIT, OBJECT, SOLID,
    WALL; WALL_EXCEPT_PLAYER is a door), and the world position of its top-left corner."""
    g = room.get("grid")
    if not g or not g.get("colls"):
        return None
    w, h = int(room.get("w", 15)), int(room.get("h", 9))
    c = g["colls"]
    c = np.array([int(v) for v in c.split(",")] if isinstance(c, str) else c, dtype=np.int32)
    if c.size != w * h:
        return None
    mask = ((c >= 1) & (c <= 4)).reshape(h, w)
    gx = float(room.get("g0_x", float(room.get("tl_x", 60.0)) - TILE / 2))
    gy = float(room.get("g0_y", float(room.get("tl_y", 140.0)) - TILE / 2))
    return mask, gx - TILE / 2, gy - TILE / 2


def _blocked(pos: np.ndarray, solids, reach: float) -> np.ndarray:
    """(B,) whether a box of half-size `reach` around each position touches a solid tile."""
    mask, ox, oy = solids
    h, w = mask.shape
    out = np.zeros(len(pos), dtype=bool)
    for sx in (-reach, reach):
        for sy in (-reach, reach):
            c = np.clip(((pos[:, 0] + sx - ox) // TILE).astype(int), 0, w - 1)
            r = np.clip(((pos[:, 1] + sy - oy) // TILE).astype(int), 0, h - 1)
            out |= mask[r, c]
    return out


def _roll(pos: np.ndarray, vel: np.ndarray, dirs: np.ndarray, accel: float, n: int,
          box: tuple[float, float, float, float], solids=None, reach: float = 7.0,
          ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Advance (B, 2) states holding (B, 2) directions for n updates: (B, n, 2) path, end
    state. Moves along x then y; a step into a solid tile is undone and that axis stops."""
    x0, y0, x1, y1 = box
    pos, vel = pos.copy(), vel.copy()
    out = np.empty((len(pos), n, 2))
    for t in range(n):
        vel = vel * physics.FRICTION + dirs * accel
        for ax, (lo, hi) in enumerate(((x0, x1), (y0, y1))):
            new = pos.copy()
            new[:, ax] = np.clip(pos[:, ax] + vel[:, ax] * physics.VEL_TO_DISP, lo, hi)
            if solids is not None:
                stop = _blocked(new, solids, reach) & ~_blocked(pos, solids, reach)
                new[stop, ax] = pos[stop, ax]
                vel[stop, ax] = 0.0
            pos = new
        out[:, t] = pos
    return out, pos, vel


def _player_paths(pl: dict, room: dict, horizon: int, commit: int = 0) -> np.ndarray:
    """Positions of Isaac over `horizon` updates.

    commit == 0: (9, 1, horizon, 2), holding each move throughout.
    commit > 0: (9, 9, horizon, 2), move a for `commit` updates, then move b.
    """
    speed = max(float(pl.get("speed", 1.0)), 0.1)
    accel = physics.MAX_VEL_PER_SPEED * speed * (1 - physics.FRICTION)
    box = _bounds(pl, room)
    solids = _solids(room)
    reach = 0.7 * float(pl.get("size", 10.0))
    p0 = np.tile([float(pl["x"]), float(pl["y"])], (S.N_MOVE, 1))
    v0 = np.tile([float(pl.get("vx", 0.0)), float(pl.get("vy", 0.0))], (S.N_MOVE, 1))
    if commit <= 0:
        path, _, _ = _roll(p0, v0, _DIRS, accel, horizon, box, solids, reach)
        return path[:, None]
    first, p1, v1 = _roll(p0, v0, _DIRS, accel, commit, box, solids, reach)          # (9, c, 2)
    p1 = np.repeat(p1, S.N_MOVE, 0)
    v1 = np.repeat(v1, S.N_MOVE, 0)
    d2 = np.tile(_DIRS, (S.N_MOVE, 1))
    rest, _, _ = _roll(p1, v1, d2, accel, horizon - commit, box, solids, reach)      # (81, H-c, 2)
    first = np.repeat(first[:, None], S.N_MOVE, 1)                   # (9, 9, c, 2)
    return np.concatenate([first, rest.reshape(S.N_MOVE, S.N_MOVE, -1, 2)], 2)


def _movers(raw: dict, cfg: ShieldConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Linear threats: positions (N, 2), velocities per update (N, 2), radii (N,)."""
    rows = []
    for p in raw.get("projectiles", []):
        rows.append((p["x"], p["y"], p.get("vx", 0.0), p.get("vy", 0.0), p.get("size", 5.0)))
    if cfg.contact:
        for n in raw.get("npcs", []):
            if not n.get("active", True) or n.get("coll", 1) == 0 or not n.get("visible", True):
                continue
            if n.get("hp", 1.0) <= 0:
                continue
            if np.hypot(n.get("vx", 0.0), n.get("vy", 0.0)) < cfg.contact_min_speed:
                continue
            rows.append((n["x"], n["y"], n.get("vx", 0.0), n.get("vy", 0.0), n.get("size", 13.0)))
    if not rows:
        z = np.zeros((0, 2))
        return z, z, np.zeros(0)
    a = np.asarray(rows, dtype=np.float64)
    return a[:, 0:2], a[:, 2:4] * S.ENTITY_VELOCITY_PER_UPDATE, a[:, 4]


def _seg_dist(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distances from points p (..., 2) to segments a-b (L, 2): (..., L)."""
    ab = b - a                                         # (L, 2)
    ap = p[..., None, :] - a                           # (..., L, 2)
    denom = np.maximum((ab * ab).sum(-1), 1e-9)
    t = np.clip((ap * ab).sum(-1) / denom, 0.0, 1.0)
    d = ap - t[..., None] * ab
    return np.sqrt((d * d).sum(-1))


def first_hit(raw: dict, cfg: ShieldConfig | None = None) -> np.ndarray:
    """For each of the 9 moves, the first game update (1-based) at which it collides
    with a predicted threat, on its best continuation (cfg.commit > 0) or held
    (cfg.commit == 0); NO_HIT if it stays clear for the whole horizon."""
    cfg = cfg or DEFAULT
    pl, room = raw["player"], raw.get("room", {})
    H = cfg.horizon
    paths = _player_paths(pl, room, H, cfg.commit if 0 < cfg.commit < H else 0)  # (9, K, H, 2)
    pr = float(pl.get("size", 10.0))
    hit = np.zeros(paths.shape[:3], dtype=bool)
    pos, vel, rad = _movers(raw, cfg)
    if len(rad):
        steps = np.arange(1, H + 1, dtype=np.float64)
        th = pos[None] + vel[None] * steps[:, None, None]              # (H, N, 2)
        d = np.linalg.norm(paths[..., None, :] - th, axis=-1)           # (9, K, H, N)
        hit |= (d < (pr + rad + cfg.margin)).any(-1)
    if cfg.lasers and raw.get("lasers"):
        las = raw["lasers"]
        a = np.array([[z["x"], z["y"]] for z in las], dtype=np.float64)
        b = np.array([[z.get("ex", z["x"]), z.get("ey", z["y"])] for z in las], dtype=np.float64)
        half = np.array([z.get("size", 6.0) for z in las], dtype=np.float64) / 2
        left = np.array([z.get("timeout", H) if z.get("timeout", -1) >= 0 else H for z in las])
        circle = np.array([bool(z.get("circle")) for z in las])
        d = _seg_dist(paths, a, b)                                      # (9, K, H, L)
        live = np.arange(1, H + 1)[:, None] <= left[None]               # (H, L)
        close = (d < (half + pr + cfg.margin)) & live & ~circle
        hit |= close.any(-1)
    first = np.where(hit.any(-1), hit.argmax(-1) + 1, NO_HIT)           # (9, K)
    return first.max(1)                                                 # best continuation


def choose(raw: dict, move: int, cfg: ShieldConfig | None = None,
           prefs: np.ndarray | None = None) -> tuple[int, bool, np.ndarray]:
    """(move to play, vetoed?, first_hit per move). Keeps `move` unless it collides.

    A vetoed move is replaced by the safe move the policy prefers most (`prefs`: its 9
    move logits or probabilities), or, without prefs, the safe move closest in direction.
    With no safe move, the one that collides latest."""
    fh = first_hit(raw, cfg)
    if fh[move] >= NO_HIT:
        return move, False, fh
    safe = np.flatnonzero(fh >= NO_HIT)
    if len(safe) == 0:
        best = int(np.argmax(fh))
        return best, best != move, fh
    if prefs is not None:
        score = np.asarray(prefs, dtype=np.float64)[safe]
    else:
        want = _DIRS[move]
        score = _DIRS[safe] @ want if np.any(want) else -np.hypot(*_DIRS[safe].T)
    return int(safe[np.argmax(score)]), True, fh
