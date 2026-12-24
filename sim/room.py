"""Room layouts and tile queries (JAX, jit/vmap-safe)."""

from __future__ import annotations

import jax
import jax.numpy as jnp
import numpy as np

from sim import config as C


def _layout_tables():
    """Per generated shape: base tiles, door slots (padded to 8), the floor tile inside
    each door. NumPy constants, built once at import."""
    base, doors, inner, ok = [], [], [], []
    for shape in C.LAYOUT_SHAPES:
        t, ds = C.layout_tiles(shape)
        ins = []
        for c, r in ds:
            nb = [(c + dc, r + dr) for dc, dr in ((0, 1), (0, -1), (1, 0), (-1, 0))
                  if 0 <= r + dr < C.GRID_H and 0 <= c + dc < C.GRID_W]
            ins.append(next((cc, rr) for cc, rr in nb if t[rr, cc] == C.FLOOR))
        pad = 8 - len(ds)
        base.append(t)
        doors.append(ds + [(0, 0)] * pad)
        inner.append(ins + [(0, 0)] * pad)
        ok.append([True] * len(ds) + [False] * pad)
    return (np.stack(base), np.array(doors, np.int32), np.array(inner, np.int32),
            np.array(ok, bool))


BASE, DOOR_SLOTS, DOOR_INNER, DOOR_OK = _layout_tables()


def solid_masks(tiles: jax.Array) -> tuple[jax.Array, jax.Array, jax.Array]:
    """(walk, fly, shot) solidity, each (H, W) bool.

    Walkers are stopped by walls, closed doors, rocks, poop, fires and pits; flyers only
    by walls and doors; tears and projectiles by walls, doors, rocks, poop and fires
    (they cross pits). Spikes block nothing.
    """
    wall = (tiles == C.WALL) | (tiles == C.DOOR) | (tiles == C.VOID) | (tiles == C.OUTSIDE)
    rock = (tiles == C.ROCK) | (tiles == C.POOP) | (tiles == C.FIRE)
    pit = tiles == C.PIT
    return wall | rock | pit, wall, wall | rock


def tile_of(pos: jax.Array) -> tuple[jax.Array, jax.Array]:
    """(col, row) int32 of the tile containing `pos` (..., 2)."""
    cr = jnp.floor(pos / C.TILE + 0.5).astype(jnp.int32)
    return cr[..., 0], cr[..., 1]


def solid_at(solid: jax.Array, col: jax.Array, row: jax.Array) -> jax.Array:
    """Lookup with everything outside the grid counted as solid."""
    h, w = solid.shape
    inside = (col >= 0) & (col < w) & (row >= 0) & (row < h)
    return solid[jnp.clip(row, 0, h - 1), jnp.clip(col, 0, w - 1)] | ~inside


def _sweep_axis(a, b, d, r, solid, axis: int):
    """Move coordinate `a` by `d` along `axis`; stop flush at the first solid tile.

    The mover is treated as a box of half-size `r` (close enough to a circle on a
    40-unit grid). `b` is the perpendicular coordinate. One tile of lookahead is
    enough because every speed in the sim is well under a tile per update.

    A body can overlap a solid tile beside it: big ones next to a wall, or spawned in a
    corner. That side doesn't block it (up to v1.15 it read as a tile ahead and pushed the
    body into the wall for good), and stopping never moves it backward.
    """
    new = a + d
    s = jnp.sign(d)
    lead = jnp.floor((new + s * r) / C.TILE + 0.5).astype(jnp.int32)
    eps = 1e-3
    p0 = jnp.floor((b - r + eps) / C.TILE + 0.5).astype(jnp.int32)
    p1 = jnp.floor((b + r - eps) / C.TILE + 0.5).astype(jnp.int32)
    own = jnp.floor(a / C.TILE + 0.5).astype(jnp.int32)
    mid = jnp.floor(b / C.TILE + 0.5).astype(jnp.int32)
    at = (lambda i, p: solid_at(solid, i, p)) if axis == 0 else (lambda i, p: solid_at(solid, p, i))
    hit = (at(lead, mid) | (at(lead, p0) & ~at(own, p0)) | (at(lead, p1) & ~at(own, p1)))
    hit = hit & (d != 0)
    edge = lead * C.TILE - s * (C.TILE / 2)
    stop = s * jnp.maximum(s * (edge - s * (r + eps)), s * a)
    return jnp.where(hit, stop, new), hit


def move_box(pos, disp, r, solid):
    """Move by `disp` (2,) with x then y resolved against `solid`. Returns (pos, blocked (2,))."""
    x, bx = _sweep_axis(pos[0], pos[1], disp[0], r, solid, 0)
    y, by = _sweep_axis(pos[1], x, disp[1], r, solid, 1)
    return jnp.stack([x, y]), jnp.stack([bx, by])


def _dilate(m: jax.Array) -> jax.Array:
    p = jnp.pad(m, 1)
    return m | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]


def flood(start: jax.Array, passable: jax.Array, iters: int = 64) -> jax.Array:
    """Tiles reachable from `start` (H, W) bool through 4-connected `passable` tiles."""
    return jax.lax.fori_loop(0, iters, lambda _, m: _dilate(m) & passable, start & passable)


CORRIDOR_H, CORRIDOR_W = C.ROOM_H - 2, C.ROOM_W - 2     # a 1x1 room's floor: 7 x 13


def corridor_rocks(key: jax.Array, keep: jax.Array) -> jax.Array:
    """Rock walls that turn a 1x1 room's floor into 1-tile corridors: (GRID_H, GRID_W) bool.

    A binary-tree maze on the floor tiles with even (row, col) offsets (4 x 7 cells): each
    cell opens east or south (whichever exists), so every cell is connected. Tiles between
    two cells stay rock with probability `keep` (gaps make loops and short cuts); tiles
    between four cells are always rock. Mirrored at random so the maze's open edge corridors
    can be on any side.
    """
    k_e, k_k, k_h, k_v = jax.random.split(key, 4)
    ih, iw = CORRIDOR_H, CORRIDOR_W
    ch, cw = (ih + 1) // 2, (iw + 1) // 2
    has_e = (jnp.arange(cw) < cw - 1)[None, :]
    has_s = (jnp.arange(ch) < ch - 1)[:, None]
    east = jax.random.uniform(k_e, (ch, cw)) < 0.5
    carve_e = has_e & (east | ~has_s)
    carve_s = has_s & ~carve_e
    open_ = jnp.zeros((ih, iw), bool).at[0::2, 0::2].set(True)
    open_ = open_.at[0::2, 1::2].set(carve_e[:, :-1]).at[1::2, 0::2].set(carve_s[:-1, :])
    r, c = jnp.arange(ih)[:, None] % 2, jnp.arange(iw)[None, :] % 2
    pillar = (r == 1) & (c == 1)
    between = (r + c == 1) & ~open_
    rock = pillar | (between & (jax.random.uniform(k_k, (ih, iw)) < keep))
    rock = jnp.where(jax.random.uniform(k_h) < 0.5, rock[:, ::-1], rock)
    rock = jnp.where(jax.random.uniform(k_v) < 0.5, rock[::-1, :], rock)
    return jnp.zeros((C.GRID_H, C.GRID_W), bool).at[1:1 + ih, 1:1 + iw].set(rock)


N_RECT = sum(C.LAYOUTS[s][2] is None for s in C.LAYOUT_SHAPES)   # rooms that aren't an L
assert all(C.LAYOUTS[s][2] is None for s in C.LAYOUT_SHAPES[:N_RECT])   # ... come first
_LAYOUT_HW = np.array([C.LAYOUTS[s][:2] for s in C.LAYOUT_SHAPES], np.int32)


def _lake(key: jax.Array, li: jax.Array, corridor: jax.Array, cfg: C.SimConfig):
    """v1.14: (pit band (GRID_H, GRID_W) bool, the clingers' wall or -1). The band runs
    wall to wall, `lake_depth` tiles deep: along one wall, or anywhere across the room with
    at least 2 rows (or columns) of floor on both sides."""
    k = jax.random.split(key, 7)
    rect = (li < N_RECT) & ~corridor
    cling = rect & (jax.random.uniform(k[0]) < cfg.cling_prob)
    p = jnp.where(cling, cfg.cling_lake_prob if cfg.cling_prob > 0 else 0.0, cfg.lake_prob)
    lake = rect & (jax.random.uniform(k[1]) < p)
    side = jax.random.randint(k[2], (), 0, 4)
    vertical = side >= 2                                   # the band spans columns
    h, w = jnp.asarray(_LAYOUT_HW)[li]
    n = jnp.where(vertical, w, h)                          # tiles across, walls included
    depth = jnp.minimum(jax.random.randint(k[3], (), cfg.lake_depth[0], cfg.lake_depth[1] + 1),
                        n - 2 - 4)
    strip = cling | (jax.random.uniform(k[4]) < cfg.lake_strip_prob)
    far_side = (side == C.CLING_BOTTOM) | (side == C.CLING_RIGHT)
    a_strip = jnp.where(far_side, n - 1 - depth, 1)
    a_mid = jax.random.randint(k[5], (), 3, jnp.maximum(n - 3 - depth + 1, 4))
    a = jnp.where(strip, a_strip, a_mid)
    i = jnp.where(vertical, jnp.arange(C.GRID_W)[None, :], jnp.arange(C.GRID_H)[:, None])
    return lake & (i >= a) & (i < a + depth), jnp.where(cling, side, -1).astype(jnp.int32)


def random_layout(key: jax.Array, cfg: C.SimConfig):
    """A room of a random shape (cfg.shape_probs over config.LAYOUT_SHAPES) in a
    (GRID_H, GRID_W) grid: wall ring (and an L's inner walls), random closed doors;
    inside random rocks, pits, poop, fireplaces and spikes. A share of 1x1 rooms
    (cfg.corridor_prob) gets rock corridors in place of scattered rocks; some rooms get a
    pit lake (`_lake`). Returns (tiles, layout index, corridor flag, the wall-clingers' side
    or -1, the tiles inside doors that stick out into the lake)."""
    k_rd, k_pd, k_r, k_p, k_d = jax.random.split(key, 5)
    li = jax.random.categorical(jax.random.fold_in(key, 2),
                                jnp.log(jnp.array(cfg.shape_probs, jnp.float32)))
    tiles = jnp.asarray(BASE)[li]
    border = tiles != C.FLOOR          # walls, the void and the outside stay as they are

    rd = jax.random.uniform(k_rd, (), minval=cfg.rock_density[0], maxval=cfg.rock_density[1])
    pd = jax.random.uniform(k_pd, (), minval=cfg.pit_density[0], maxval=cfg.pit_density[1])
    rock = jax.random.uniform(k_r, tiles.shape) < rd
    k_c = jax.random.split(jax.random.fold_in(key, 3), 3)
    corridor = (li == 0) & (jax.random.uniform(k_c[0]) < cfg.corridor_prob)
    keep = jax.random.uniform(k_c[1], (), minval=cfg.corridor_keep[0],
                              maxval=cfg.corridor_keep[1])
    rock = jnp.where(corridor, corridor_rocks(k_c[2], keep), rock)
    pd = jnp.where(corridor, 0.0, pd)  # a pit in a 1-tile corridor would seal it off
    pit = (jax.random.uniform(k_p, tiles.shape) < pd) & ~rock
    tiles = jnp.where(~border & rock, C.ROCK, tiles)
    tiles = jnp.where(~border & pit, C.PIT, tiles)
    k_o = jax.random.split(jax.random.fold_in(key, 1), 6)
    for i, (code, rng) in enumerate(((C.POOP, cfg.poop_density), (C.FIRE, cfg.fire_density),
                                     (C.SPIKES, cfg.spike_density))):
        dens = jax.random.uniform(k_o[2 * i], (), minval=rng[0], maxval=rng[1])
        put = (jax.random.uniform(k_o[2 * i + 1], tiles.shape) < dens) & (tiles == C.FLOOR)
        tiles = jnp.where(~border & put, code, tiles)

    lake, cling = _lake(jax.random.fold_in(key, 4), li, corridor, cfg)
    tiles = jnp.where(~border & lake, C.PIT, tiles)

    # Doors, with the tile just inside each one kept clear (rooms always have an entrance).
    slots, inner, ok = (jnp.asarray(DOOR_SLOTS)[li], jnp.asarray(DOOR_INNER)[li],
                        jnp.asarray(DOOR_OK)[li])
    has_door = (jax.random.uniform(k_d, (slots.shape[0],)) < cfg.door_prob) & ok
    for i in range(slots.shape[0]):
        c, r = slots[i, 0], slots[i, 1]
        tiles = tiles.at[r, c].set(jnp.where(has_door[i], C.DOOR, tiles[r, c]))
        ic, ir = inner[i, 0], inner[i, 1]
        tiles = tiles.at[ir, ic].set(jnp.where(ok[i], C.FLOOR, tiles[ir, ic]))
    return tiles, li, corridor, cling, lake & (tiles == C.FLOOR)


_N8 = ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))   # (dr, dc)


def firing_spots(reach: jax.Array, shot_solid: jax.Array, n: int) -> jax.Array:
    """Tiles that a straight shot of at most `n` tiles from a `reach` tile gets to."""
    out = jnp.zeros_like(reach)
    for dr, dc in _N8[:4]:
        m = reach
        for _ in range(n):
            m = _shift(m, dr, dc, False) & ~shot_solid
            out = out | m
    return out


FIELD_ITERS = 48       # enough for any path in a 28x16 room, L rooms included
FAR = 1e4              # field value of unreachable tiles


def _shift(a: jax.Array, dr: int, dc: int, fill) -> jax.Array:
    """b[r, c] = a[r + dr, c + dc], `fill` past the edge."""
    h, w = a.shape
    p = jnp.pad(a, 1, constant_values=fill)
    return p[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]


def walk_field(passable: jax.Array, col: jax.Array, row: jax.Array,
               iters: int = FIELD_ITERS) -> jax.Array:
    """Steps from every tile to (col, row) through `passable` tiles, 8-connected with
    diagonal steps only where both side tiles are open (no corner cutting); a diagonal
    costs 1, so in open floor this is the Chebyshev tile distance. FAR = unreachable."""
    h, w = passable.shape
    target = (jnp.arange(h)[:, None] == row) & (jnp.arange(w)[None, :] == col)
    d = jnp.where(target, 0.0, FAR)
    corner_ok = [_shift(passable, dr, 0, False) & _shift(passable, 0, dc, False)
                 if dr and dc else None for dr, dc in _N8]

    def body(_, d):
        best = d
        for (dr, dc), ok in zip(_N8, corner_ok, strict=True):
            n = _shift(d, dr, dc, FAR) + 1.0
            best = jnp.minimum(best, n if ok is None else jnp.where(ok, n, FAR))
        return jnp.where(passable | target, best, FAR)

    return jax.lax.fori_loop(0, iters, body, d)


def field_dir(field: jax.Array, pos: jax.Array, goal: jax.Array) -> jax.Array:
    """Unit direction (2,) for a walker at `pos` heading to `goal` along `field`
    (walk_field toward goal's tile): straight at the goal when the field shows no
    detour (or no path at all), else toward the neighbouring tile closest to the goal."""
    h, w = field.shape
    c, r = tile_of(pos)
    gc, gr = tile_of(goal)
    here = field[jnp.clip(r, 0, h - 1), jnp.clip(c, 0, w - 1)]
    cheb = jnp.maximum(jnp.abs(c - gc), jnp.abs(r - gr)).astype(jnp.float32)
    off = jnp.array(_N8, jnp.int32)
    nr, nc = r + off[:, 0], c + off[:, 1]
    inside = (nr >= 0) & (nr < h) & (nc >= 0) & (nc < w)
    vals = jnp.where(inside, field[jnp.clip(nr, 0, h - 1), jnp.clip(nc, 0, w - 1)], FAR)
    k = jnp.argmin(vals)
    to_tile = jnp.stack([nc[k], nr[k]]).astype(jnp.float32) * C.TILE - pos
    straight = (here <= cheb) | (here >= FAR) | (vals[k] >= here)
    v = jnp.where(straight, goal - pos, to_tile)
    return v / jnp.maximum(jnp.linalg.norm(v), 1e-3)
