"""The walking path from the player to the nearest enemy (schema v7 `path_*` features).

Written once against an array module `xp` (NumPy in the encoder, `jax.numpy` in the
sim) so both compute the same numbers; `tests/test_sim_parity.py` checks it.

The field is the walking distance from every tile to the nearest enemy's tile:
8-connected, a diagonal step only where both side tiles are open (no corner cutting),
costing sqrt(2), a straight step 1 (octile distance, so in open floor the first step
points straight at the enemy). Enemy tiles are sources even when the enemy stands on
something solid (a flyer over a rock or pit). The player's own tile always counts as
open. The hint is the step from the player's tile to its lowest neighbour.

`passable` and `sources` are (H, W) bool. Distances are float32 and exact sums of 1 and
DIAG, so NumPy and JAX agree bit for bit; ties go to the first neighbour in N8 order.
"""

from __future__ import annotations

import numpy as np

from bridge import schema as S

N8 = ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))   # (dr, dc)
DIAG = np.float32(1.4142135)
FAR = np.float32(1e4)
ZERO = np.float32(0.0)
_UNIT = np.array([(dc, dr) for dr, dc in N8], np.float32)
UNIT = _UNIT / np.linalg.norm(_UNIT, axis=1, keepdims=True)      # (8, 2) as (dx, dy)


def _shift(xp, a, dr: int, dc: int, fill):
    """out[r, c] = a[r + dr, c + dc], `fill` past the edge."""
    h, w = a.shape
    p = xp.pad(a, 1, constant_values=fill)
    return p[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]


def _corner_ok(xp, passable):
    return [(_shift(xp, passable, dr, 0, False) & _shift(xp, passable, 0, dc, False))
            if dr and dc else None for dr, dc in N8]


def relax(xp, d, passable, sources, corner_ok):
    """One Bellman pass: each open tile takes its cheapest neighbour + the step cost."""
    best = d
    for (dr, dc), ok in zip(N8, corner_ok, strict=True):
        n = _shift(xp, d, dr, dc, FAR) + (DIAG if dr and dc else np.float32(1.0))
        if ok is not None:
            n = xp.where(ok, n, FAR)
        best = xp.minimum(best, n)
    return xp.where(sources, ZERO, xp.where(passable, best, FAR))


def field(xp, passable, sources, iters: int = S.PATH_ITERS, loop=None):
    """Walking distance to the nearest source. `loop(n, body, init)`: jax.lax.fori_loop in
    the sim; None runs a Python loop that stops once nothing changes (same result)."""
    d = xp.where(sources, ZERO, FAR).astype(np.float32)
    ok = _corner_ok(xp, passable)
    if loop is not None:
        return loop(0, iters, lambda _, d: relax(xp, d, passable, sources, ok), d)
    for _ in range(iters):
        nd = relax(xp, d, passable, sources, ok)
        if bool((nd == d).all()):
            break
        d = nd
    return d


def field_np(passable, sources, iters: int = S.PATH_ITERS):
    """`field` for NumPy, about 5x faster: neighbours are slices of one padded buffer
    instead of a fresh pad per shift. The same float32 sums and minimums, so the same
    bits (tests/test_encode.py checks it against `field`)."""
    h, w = passable.shape
    pp = np.zeros((h + 2, w + 2), bool)
    pp[1:-1, 1:-1] = passable
    sl = [(slice(1 + dr, 1 + dr + h), slice(1 + dc, 1 + dc + w)) for dr, dc in N8]
    ok = [pp[1 + dr:1 + dr + h, 1:-1] & pp[1:-1, 1 + dc:1 + dc + w] if dr and dc else None
          for dr, dc in N8]
    cost = [DIAG if dr and dc else np.float32(1.0) for dr, dc in N8]
    blocked = ~passable & ~sources
    dp = np.full((h + 2, w + 2), FAR, np.float32)
    d = dp[1:-1, 1:-1]
    d[sources] = ZERO
    for _ in range(iters):
        best = d.copy()
        for (rs, cs), k, c in zip(sl, ok, cost, strict=True):
            n = dp[rs, cs] + c
            if k is not None:
                n[~k] = FAR
            np.minimum(best, n, out=best)
        best[blocked] = FAR
        best[sources] = ZERO
        if np.array_equal(best, d):
            break
        d[...] = best
    return d.copy()


def hint(xp, passable, sources, col, row, loop=None):
    """-> (dx, dy, dist_tiles, reachable): the first step from tile (col, row) toward the
    nearest source and the path length (FAR when unreachable). (col, row) must be inside."""
    h, w = passable.shape
    here_mask = (xp.arange(h)[:, None] == row) & (xp.arange(w)[None, :] == col)
    passable = passable | here_mask
    d = (field_np(passable, sources) if xp is np and loop is None
         else field(xp, passable, sources, loop=loop))
    dp = xp.pad(d, 1, constant_values=FAR)
    pp = xp.pad(passable, 1, constant_values=False)
    r, c = row + 1, col + 1
    vals = []
    for dr, dc in N8:
        v = dp[r + dr, c + dc]
        if dr and dc:
            v = xp.where(pp[r + dr, c] & pp[r, c + dc], v, FAR)
        vals.append(v)
    vals = xp.stack(vals)
    k = xp.argmin(vals)
    here = dp[r, c]
    step = (here < FAR) & (vals[k] < here)
    unit = xp.asarray(UNIT)[k]
    return (xp.where(step, unit[0], ZERO), xp.where(step, unit[1], ZERO), here, here < FAR)


def features(xp, dx, dy, dist, reachable):
    """(path_dx, path_dy, path_dist, path_none) as in schema.PLAYER_FEATURES."""
    one = np.float32(1.0)
    scaled = xp.where(reachable, xp.minimum(dist, np.float32(S.PATH_DIST_SCALE))
                      / np.float32(S.PATH_DIST_SCALE), one)
    return dx, dy, scaled, xp.where(reachable, ZERO, one)
