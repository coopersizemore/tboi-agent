"""The low-level policy network (SPEC §12.1), written once for NumPy and JAX.

`forward(params, obs, arch, xp)` takes the array module as `xp`: `numpy` for
inference on the Windows side (agent/policy_numpy.py), `jax.numpy` inside the
jitted training step (train/bc.py). One implementation means the exported
policy computes exactly what was trained. This module imports only NumPy, so
the Windows side never touches JAX.

Architecture:
- player + room vectors -> dense
- each entity set (enemies, projectiles, hazards): shared per-slot MLP, then
  masked max and mean pooling plus the slot count (permutation-invariant and
  mask-aware)
- tiles (9x15xC egocentric window): 3x3 conv, 3x3 conv stride 2, dense
- concat -> trunk MLP -> factored heads: move (9), shoot (5), and for PPO a
  value head (1), read with `forward_value`

`use_active` stays masked until M6 (another head on the same trunk). The value
head is optional: BC exports don't have one, and `add_value_head` gives a loaded
policy a fresh one (BC-initialized PPO). `active_item` (the raw id) isn't an
input yet: the demo data is too small to embed item ids, and `has_active` /
`active_charge` are in `player`.

Inputs are standardized with per-feature mean/std from the training set,
stored next to the weights (`stats`), so callers pass raw encoder output.

`Arch.prev_action = False` zeroes the previous-action one-hots in `player`.
Humans hold keys for many steps, so a network that sees its previous action
can score high accuracy by repeating it and never learn when to change (the
"copycat" problem in behavior cloning); bc.py reports accuracy on the steps
where the human changed action to show how much of the score that is.

`Arch.self_motion = False` removes every trace of the player's own movement,
not just the previous action. The player's velocity is the result of the last
key held, so it gives the previous action away too: the first room-eval run
(prev_action off, 2026-12-18) stood still on 84% of combat steps, because "not
moving -> keep not moving" was right 98% of the time in the demos. The encoder
also stores enemy and projectile velocities *relative to the player*, so a
standing enemy "moves" whenever the player does. With `self_motion` off,
`preprocess` turns those back into absolute velocities, recomputes the
projectiles' `tca`/`dca` as if the player stood still, and the player's own
`vx`/`vy` and previous action are zeroed. Isaac's velocity decays by ~0.78 per
update (agent/physics.py), so momentum barely outlasts one decision step and
little is lost. This is a policy-side transform: the schema is unchanged.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from bridge import schema as S

ENTITY_SETS = ("enemies", "projectiles", "hazards")
VECTOR_KEYS = ("player", "room")
# Groups that `upgrade` can widen, with the code's features.
_GROUPS = {"player": S.PLAYER_FEATURES, "enemies": S.ENEMY_FEATURES,
           "projectiles": S.PROJECTILE_FEATURES, "hazards": S.HAZARD_FEATURES,
           "tiles": S.TILE_CHANNELS}
FORMAT = "tboi-policy-v1"


@dataclass(frozen=True)
class Arch:
    vec_hidden: int = 128
    ent_hidden: int = 64
    conv: tuple[int, int] = (16, 32)
    tile_hidden: int = 128
    trunk: tuple[int, ...] = (256, 256)
    prev_action: bool = False         # see the previous move/shoot (default off: SPEC M3)
    self_motion: bool = True          # see own velocity/previous action (False: removed)

    @staticmethod
    def from_dict(d: dict) -> Arch:
        d = dict(d)
        for k in ("conv", "trunk"):
            if k in d:
                d[k] = tuple(int(x) for x in d[k])
        return Arch(**d)


PREV_ACTION_FEATURES = np.array(
    [f.startswith(("prev_move_", "prev_shoot_")) for f in S.PLAYER_FEATURES])
_NO_PREV = (~PREV_ACTION_FEATURES).astype(np.float32)
SELF_MOTION_FEATURES = PREV_ACTION_FEATURES | np.isin(S.PLAYER_FEATURES, ("vx", "vy"))
_NO_SELF_MOTION = (~SELF_MOTION_FEATURES).astype(np.float32)
_PVX, _PVY = S.PLAYER_FEATURES.index("vx"), S.PLAYER_FEATURES.index("vy")


def _dims() -> dict[str, int]:
    return {k: S.OBS_SPEC[k][0][-1] for k in (*VECTOR_KEYS, *ENTITY_SETS)}


def _conv_out_hw() -> tuple[int, int]:
    """Spatial size after the stride-2 conv ('same' padding)."""
    return (S.WINDOW_H + 1) // 2, (S.WINDOW_W + 1) // 2


def _dense(rng: np.random.Generator, n_in: int, n_out: int, scale: float = 1.0
           ) -> tuple[np.ndarray, np.ndarray]:
    w = rng.normal(0.0, np.sqrt(2.0 / n_in) * scale, (n_in, n_out)).astype(np.float32)
    return w, np.zeros(n_out, np.float32)


def init_params(arch: Arch, seed: int = 0, value: bool = False) -> dict[str, np.ndarray]:
    """Trainable weights, flat: "<layer>/w", "<layer>/b". `value` adds the PPO value head."""
    rng = np.random.default_rng(seed)
    dims = _dims()
    p: dict[str, np.ndarray] = {}

    def add(name: str, n_in: int, n_out: int, scale: float = 1.0) -> None:
        p[f"{name}/w"], p[f"{name}/b"] = _dense(rng, n_in, n_out, scale)

    add("vec", dims["player"] + dims["room"], arch.vec_hidden)
    for k in ENTITY_SETS:
        add(f"{k}/0", dims[k], arch.ent_hidden)
        add(f"{k}/1", arch.ent_hidden, arch.ent_hidden)
    c_in = len(S.TILE_CHANNELS)
    c1, c2 = arch.conv
    add("conv0", 9 * c_in, c1)
    add("conv1", 9 * c1, c2)
    oh, ow = _conv_out_hw()
    add("tiles", oh * ow * c2, arch.tile_hidden)
    n = arch.vec_hidden + len(ENTITY_SETS) * (2 * arch.ent_hidden + 1) + arch.tile_hidden
    for i, h in enumerate(arch.trunk):
        add(f"trunk/{i}", n, h)
        n = h
    add("head/move", n, S.N_MOVE, scale=0.01)
    add("head/shoot", n, S.N_SHOOT, scale=0.01)
    if value:
        add("head/value", n, 1, scale=0.01)
    return p


def add_value_head(params: dict, arch: Arch, seed: int = 0) -> dict:
    """`params` plus a freshly initialized value head (unchanged if it has one)."""
    if "head/value/w" in params:
        return dict(params)
    n = arch.trunk[-1] if arch.trunk else params["head/move/w"].shape[0]
    w, b = _dense(np.random.default_rng(seed + 7919), n, 1, scale=0.01)
    return {**params, "head/value/w": w, "head/value/b": b}


def identity_stats() -> dict[str, np.ndarray]:
    dims = _dims()
    out = {}
    for k, d in dims.items():
        out[f"{k}/mean"] = np.zeros(d, np.float32)
        out[f"{k}/std"] = np.ones(d, np.float32)
    return out


def compute_stats(obs: dict[str, np.ndarray], arch: Arch | None = None
                  ) -> dict[str, np.ndarray]:
    """Per-feature mean/std over a batch of observations (entity sets: real slots only),
    after `preprocess` for `arch` (the inputs the network actually normalizes).

    Constant features (std ~ 0, e.g. one-hots never seen) get std 1 so they
    pass through unscaled rather than blowing up on a value seen only later.
    """
    if arch is not None:
        obs = preprocess(obs, arch, np)
    out = {}
    for k in (*VECTOR_KEYS, *ENTITY_SETS):
        x = np.asarray(obs[k], np.float64)
        if k in ENTITY_SETS:
            x = x[np.asarray(obs[f"{k}_mask"], bool)]
        x = x.reshape(-1, x.shape[-1])
        mean = x.mean(0) if len(x) else np.zeros(x.shape[-1])
        std = x.std(0) if len(x) else np.ones(x.shape[-1])
        std = np.where(std < 1e-3, 1.0, std)
        out[f"{k}/mean"] = mean.astype(np.float32)
        out[f"{k}/std"] = std.astype(np.float32)
    return out


# --------------------------------------------------------------------------- forward

def _set_col(xp, x, j: int, value):
    """x with column j (last axis) replaced by `value` (shape x.shape[:-1]); jit-safe."""
    onehot = np.arange(x.shape[-1]) == j
    return xp.where(onehot, value[..., None], x)


def preprocess(obs: dict, arch: Arch, xp=np) -> dict:
    """Raw-level input transforms before normalization (`self_motion`, see module doc)."""
    if arch.self_motion:
        return obs
    out = dict(obs)
    pvx, pvy = obs["player"][:, _PVX, None], obs["player"][:, _PVY, None]
    ef = S.ENEMY_FEATURES
    e, em = obs["enemies"], obs["enemies_mask"]          # empty slots stay all-zero
    e = _set_col(xp, e, ef.index("vx"), e[..., ef.index("vx")] + xp.where(em, pvx, 0.0))
    e = _set_col(xp, e, ef.index("vy"), e[..., ef.index("vy")] + xp.where(em, pvy, 0.0))
    out["enemies"] = e
    pf = S.PROJECTILE_FEATURES
    pr, pm = obs["projectiles"], obs["projectiles_mask"]
    dx, dy = pr[..., pf.index("dx")], pr[..., pf.index("dy")]
    vx = pr[..., pf.index("vx")] + xp.where(pm, pvx, 0.0)
    vy = pr[..., pf.index("vy")] + xp.where(pm, pvy, 0.0)
    vv = vx * vx + vy * vy
    t = xp.clip(-(dx * vx + dy * vy) / xp.maximum(vv, 1e-9), 0.0, S.TCA_HORIZON)
    t = xp.where(vv < 1e-9, 0.0, t)
    dca = xp.sqrt((dx + vx * t) ** 2 + (dy + vy * t) ** 2)
    for name, value in (("vx", vx), ("vy", vy), ("tca", t / S.TCA_HORIZON), ("dca", dca)):
        pr = _set_col(xp, pr, pf.index(name), value)
    out["projectiles"] = pr
    out["player"] = obs["player"] * _NO_SELF_MOTION
    return out


def _relu(xp, x):
    return xp.maximum(x, 0.0)


def _lin(p, name, x):
    return x @ p[f"{name}/w"] + p[f"{name}/b"]


def _conv3x3(xp, p, name, x, stride: int):
    """'same' 3x3 conv on (B, H, W, C) via im2col: shifted slices, concat, matmul."""
    _, h, w, _ = x.shape
    xpad = xp.pad(x, ((0, 0), (1, 1), (1, 1), (0, 0)))
    cols = [xpad[:, dy:dy + h:stride, dx:dx + w:stride, :]
            for dy in range(3) for dx in range(3)]
    return _lin(p, name, xp.concatenate(cols, axis=-1))


def _pool(xp, h, mask):
    """Masked max and mean over slots (B, K, H) -> (B, 2H + 1); empty sets give zeros."""
    m = mask[..., None]
    count = mask.sum(axis=1, keepdims=True).astype(h.dtype)
    mx = xp.where(m, h, -1e9).max(axis=1)
    mx = xp.where(count > 0, mx, 0.0)
    mean = (h * m).sum(axis=1) / xp.maximum(count, 1.0)
    return xp.concatenate([mx, mean, count / mask.shape[1]], axis=-1)


def forward(params: dict, stats: dict, obs: dict, arch: Arch, xp=np):
    """Batched obs (leading axis B) -> (move_logits (B, 9), shoot_logits (B, 5))."""
    z = _trunk(params, stats, obs, arch, xp)
    return _lin(params, "head/move", z), _lin(params, "head/shoot", z)


def forward_value(params: dict, stats: dict, obs: dict, arch: Arch, xp=np):
    """Batched obs -> (move_logits, shoot_logits, value (B,)). Needs the value head."""
    z = _trunk(params, stats, obs, arch, xp)
    return (_lin(params, "head/move", z), _lin(params, "head/shoot", z),
            _lin(params, "head/value", z)[..., 0])


def _trunk(params: dict, stats: dict, obs: dict, arch: Arch, xp):
    """Everything up to the heads: the trunk's last activations (B, trunk[-1])."""
    def norm(k, x):
        return (x - stats[f"{k}/mean"]) / stats[f"{k}/std"]

    obs = preprocess(obs, arch, xp)
    player = norm("player", obs["player"])
    if not arch.prev_action:
        player = player * _NO_PREV
    if not arch.self_motion:
        player = player * _NO_SELF_MOTION
    vec = xp.concatenate([player, norm("room", obs["room"])], axis=-1)
    parts = [_relu(xp, _lin(params, "vec", vec))]
    for k in ENTITY_SETS:
        mask = obs[f"{k}_mask"]
        h = _relu(xp, _lin(params, f"{k}/0", norm(k, obs[k])))
        h = _relu(xp, _lin(params, f"{k}/1", h))
        parts.append(_pool(xp, h, mask))
    t = obs["tiles"].astype(parts[0].dtype)
    t = _relu(xp, _conv3x3(xp, params, "conv0", t, 1))
    t = _relu(xp, _conv3x3(xp, params, "conv1", t, 2))
    t = t.reshape(t.shape[0], -1)
    parts.append(_relu(xp, _lin(params, "tiles", t)))
    z = xp.concatenate(parts, axis=-1)
    for i in range(len(arch.trunk)):
        z = _relu(xp, _lin(params, f"trunk/{i}", z))
    return z


# --------------------------------------------------------------------------- export

def save(path: Path | str, params: dict, stats: dict, arch: Arch, meta: dict | None = None
         ) -> None:
    """One .npz: weights ("p/..."), input stats ("s/..."), and a JSON descriptor."""
    desc = {"format": FORMAT, "schema_version": S.SCHEMA_VERSION, "arch": asdict(arch),
            "meta": meta or {}}
    arrays = {f"p/{k}": np.asarray(v, np.float32) for k, v in params.items()}
    arrays |= {f"s/{k}": np.asarray(v, np.float32) for k, v in stats.items()}
    arrays["descriptor"] = np.array(json.dumps(desc))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **arrays)


def load(path: Path | str) -> tuple[dict, dict, Arch, dict]:
    """-> (params, stats, arch, descriptor). A policy from an older schema whose only
    changes since are features appended to a group (`schema.FEATURES_ADDED`) is
    upgraded: zero weights and identity stats for the new inputs, so it computes exactly
    what it did. Any other schema difference is refused."""
    with np.load(path) as z:
        desc = json.loads(str(z["descriptor"]))
        params = {k[2:]: z[k] for k in z.files if k.startswith("p/")}
        stats = {k[2:]: z[k] for k in z.files if k.startswith("s/")}
    if desc.get("format") != FORMAT:
        raise ValueError(f"{path}: not a {FORMAT} file")
    v = desc.get("schema_version")
    if v != S.SCHEMA_VERSION:
        if not S.policy_loadable(v):
            raise ValueError(f"{path} was trained on schema v{v}, "
                             f"code is v{S.SCHEMA_VERSION}: retrain")
        params, stats = upgrade(params, stats, int(v))
        desc = {**desc, "upgraded_from": v, "schema_version": S.SCHEMA_VERSION}
    return params, stats, Arch.from_dict(desc["arch"]), desc


def upgrade(params: dict, stats: dict, version: int) -> tuple[dict, dict]:
    """Make room for the features appended to each group after schema `version`: zero rows
    where each group first meets the network, mean 0 / std 1 in its input stats."""
    added = {k: [f for v in range(version + 1, S.SCHEMA_VERSION + 1)
                 for f in S.FEATURES_ADDED[v].get(k, ())] for k in _GROUPS}
    params, stats = dict(params), dict(stats)

    def insert(name: str, at: int, n: int, every: int | None = None) -> None:
        """n zero rows before input `at` of params[name], repeated for each block of `every`."""
        w = params[name]
        blocks = [w] if every is None else np.split(w, w.shape[0] // every)
        zero = np.zeros((n, w.shape[1]), w.dtype)
        params[name] = np.concatenate([x for b in blocks for x in (b[:at], zero, b[at:])], 0)

    for k, features in _GROUPS.items():
        new = added[k]
        n_old = len(features) - len(new)
        if tuple(features[n_old:]) != tuple(new):
            raise ValueError(f"the features added to {k} aren't its last ones")
        have = (stats[f"{k}/mean"].shape[0] if k != "tiles"
                else params["conv0/w"].shape[0] / 9)
        if have != n_old:
            raise ValueError("policy doesn't match the features it would be upgraded past")
        if not new:
            continue
        if k == "tiles":                      # conv0 sees 9 tiles, channel by channel each
            insert("conv0/w", n_old, len(new), every=n_old)
            continue
        # The player's features come first in `vec`'s input, the room's after them.
        insert("vec/w" if k == "player" else f"{k}/0/w", n_old, len(new))
        stats[f"{k}/mean"] = np.concatenate([stats[f"{k}/mean"], np.zeros(len(new), np.float32)])
        stats[f"{k}/std"] = np.concatenate([stats[f"{k}/std"], np.ones(len(new), np.float32)])
    return params, stats
