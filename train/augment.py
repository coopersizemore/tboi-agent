"""Mirror augmentation for BC batches (NumPy only, so it is tested on Windows).

Isaac's rooms, physics and enemy AI are left/right and up/down symmetric, so a
demo step mirrored across the player's vertical (or horizontal) axis is another
valid demo step: positions and velocities flip sign on that axis, the tile
window flips, L-shaped rooms swap corners, and the move/shoot labels (and the
previous action in `player`) swap direction. That turns each sample into four.

Known asymmetry: when the human holds two shoot keys, `input_bits_to_action`
picks by a fixed priority (N, S, W, E), so mirrored labels for those rare
frames don't match what the game would have done.
"""

from __future__ import annotations

import numpy as np

from bridge import schema as S


def _perm(vecs: tuple[tuple[int, int], ...], axis: int) -> np.ndarray:
    """Index permutation mapping each direction to its mirror on `axis` (0 = x, 1 = y)."""
    out = []
    for v in vecs:
        m = list(v)
        m[axis] = -m[axis]
        out.append(vecs.index(tuple(m)))
    return np.array(out, np.int64)


MOVE_PERM = {ax: _perm(S.MOVE_VEC, ax) for ax in (0, 1)}
SHOOT_PERM = {ax: _perm(S.SHOOT_VEC, ax) for ax in (0, 1)}

_SHAPE_SWAP = {0: {"LTL": "LTR", "LBL": "LBR"}, 1: {"LTL": "LBL", "LTR": "LBR"}}


def _room_perm(axis: int) -> np.ndarray:
    idx = list(range(len(S.ROOM_FEATURES)))
    for a, b in _SHAPE_SWAP[axis].items():
        ia, ib = S.ROOM_FEATURES.index(f"shape_{a}"), S.ROOM_FEATURES.index(f"shape_{b}")
        idx[ia], idx[ib] = ib, ia
    return np.array(idx, np.int64)


def _player_perm_and_sign(axis: int) -> tuple[np.ndarray, np.ndarray]:
    f = S.PLAYER_FEATURES
    idx = list(range(len(f)))
    sign = np.ones(len(f), np.float32)
    sign[f.index(("vx", "vy")[axis])] = -1
    sign[f.index(("tile_dx", "tile_dy")[axis])] = -1
    sign[f.index(("path_dx", "path_dy")[axis])] = -1
    for names, perm in ((S.MOVE, MOVE_PERM[axis]), (S.SHOOT, SHOOT_PERM[axis])):
        prefix = "prev_move_" if names is S.MOVE else "prev_shoot_"
        for i, j in enumerate(perm):
            # new[prev_X_j] = old[prev_X_i]  <=>  new[k] = old[perm[k]] (perm is an involution)
            idx[f.index(prefix + names[j])] = f.index(prefix + names[i])
    return np.array(idx, np.int64), sign


def _sign(features: tuple[str, ...], axis: int, names: tuple[tuple[str, str], ...]
          ) -> np.ndarray:
    s = np.ones(len(features), np.float32)
    for pair in names:
        s[features.index(pair[axis])] = -1
    return s


_ENT_SIGN = {ax: _sign(S.ENEMY_FEATURES, ax, (("dx", "dy"), ("vx", "vy"),
                                           ("beam_dx", "beam_dy"), ("beam_cos", "beam_sin"),
                                           ("aim_dx", "aim_dy"), ("aim_cos", "aim_sin")))
             for ax in (0, 1)}
_PROJ_SIGN = {ax: _sign(S.PROJECTILE_FEATURES, ax, (("dx", "dy"), ("vx", "vy")))
              for ax in (0, 1)}
# A beam that turns clockwise turns the other way in either mirror.
_HAZ_SIGN = {ax: _sign(S.HAZARD_FEATURES, ax, (("dx", "dy"), ("cos", "sin"), ("turn", "turn")))
             for ax in (0, 1)}
_PLAYER = {ax: _player_perm_and_sign(ax) for ax in (0, 1)}
_ROOM = {ax: _room_perm(ax) for ax in (0, 1)}
_TILE_AXIS = {0: 2, 1: 1}            # batched tiles are (B, H, W, C): x flips W, y flips H


def mirror(obs: dict, move, shoot, axis: int, xp=np) -> tuple[dict, object, object]:
    """Mirror a whole batch across the player's x (axis 0) or y (axis 1) axis.

    `xp` is the array module: NumPy here and in tests, `jax.numpy` inside bc.py's
    jitted step (the batch never leaves the GPU)."""
    out = dict(obs)
    pidx, psign = _PLAYER[axis]
    out["player"] = obs["player"][:, pidx] * psign
    out["room"] = obs["room"][:, _ROOM[axis]]
    out["enemies"] = obs["enemies"] * _ENT_SIGN[axis]
    out["projectiles"] = obs["projectiles"] * _PROJ_SIGN[axis]
    out["hazards"] = obs["hazards"] * _HAZ_SIGN[axis]
    out["tiles"] = xp.flip(obs["tiles"], axis=_TILE_AXIS[axis])
    return out, xp.asarray(MOVE_PERM[axis])[move], xp.asarray(SHOOT_PERM[axis])[shoot]


def apply_mirrors(obs: dict, move, shoot, flips, axes: tuple[int, ...], xp=np
                  ) -> tuple[dict, object, object]:
    """Mirror sample i across axes[j] where flips[i, j] (bool, shape (B, len(axes)))."""
    for j, ax in enumerate(axes):
        flip = flips[:, j]
        m_obs, m_move, m_shoot = mirror(obs, move, shoot, ax, xp)
        obs = {k: _where(xp, flip, m_obs[k], v) for k, v in obs.items()}
        move = xp.where(flip, m_move, move)
        shoot = xp.where(flip, m_shoot, shoot)
    return obs, move, shoot


def random_mirror(obs: dict[str, np.ndarray], move: np.ndarray, shoot: np.ndarray,
                  rng: np.random.Generator, axes: tuple[int, ...] = (0, 1)
                  ) -> tuple[dict[str, np.ndarray], np.ndarray, np.ndarray]:
    """Mirror each sample independently with probability 1/2 per axis in `axes`."""
    flips = rng.random((len(move), len(axes))) < 0.5
    return apply_mirrors(obs, move, shoot, flips, axes)


def _where(xp, flip, a, b):
    if a is b:
        return a
    return xp.where(flip.reshape(-1, *([1] * (a.ndim - 1))), a, b)
