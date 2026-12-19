"""Room layouts and tile queries (JAX, jit/vmap-safe)."""

from __future__ import annotations

import jax
import jax.numpy as jnp

from sim import config as C


def solid_masks(tiles: jax.Array) -> tuple[jax.Array, jax.Array, jax.Array]:
    """(walk, fly, shot) solidity, each (H, W) bool.

    Walkers are stopped by walls, closed doors, rocks, poop, fires and pits; flyers only
    by walls and doors; tears and projectiles by walls, doors, rocks, poop and fires
    (they cross pits). Spikes block nothing.
    """
    wall = (tiles == C.WALL) | (tiles == C.DOOR)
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
    """
    new = a + d
    s = jnp.sign(d)
    lead = jnp.floor((new + s * r) / C.TILE + 0.5).astype(jnp.int32)
    eps = 1e-3
    p0 = jnp.floor((b - r + eps) / C.TILE + 0.5).astype(jnp.int32)
    p1 = jnp.floor((b + r - eps) / C.TILE + 0.5).astype(jnp.int32)
    if axis == 0:
        hit = solid_at(solid, lead, p0) | solid_at(solid, lead, p1)
    else:
        hit = solid_at(solid, p0, lead) | solid_at(solid, p1, lead)
    hit = hit & (d != 0)
    edge = lead * C.TILE - s * (C.TILE / 2)
    return jnp.where(hit, edge - s * (r + eps), new), hit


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


def random_layout(key: jax.Array, cfg: C.SimConfig) -> jax.Array:
    """A 1x1 room: wall ring, random closed doors; inside random rocks, pits, poop,
    fireplaces and spikes."""
    k_rd, k_pd, k_r, k_p, k_d = jax.random.split(key, 5)
    rows = jnp.arange(C.ROOM_H)[:, None]
    cols = jnp.arange(C.ROOM_W)[None, :]
    border = (rows == 0) | (rows == C.ROOM_H - 1) | (cols == 0) | (cols == C.ROOM_W - 1)
    tiles = jnp.where(border, C.WALL, C.FLOOR).astype(jnp.int32)

    rd = jax.random.uniform(k_rd, (), minval=cfg.rock_density[0], maxval=cfg.rock_density[1])
    pd = jax.random.uniform(k_pd, (), minval=cfg.pit_density[0], maxval=cfg.pit_density[1])
    rock = jax.random.uniform(k_r, tiles.shape) < rd
    pit = (jax.random.uniform(k_p, tiles.shape) < pd) & ~rock
    tiles = jnp.where(~border & rock, C.ROCK, tiles)
    tiles = jnp.where(~border & pit, C.PIT, tiles)
    k_o = jax.random.split(jax.random.fold_in(key, 1), 6)
    for i, (code, rng) in enumerate(((C.POOP, cfg.poop_density), (C.FIRE, cfg.fire_density),
                                     (C.SPIKES, cfg.spike_density))):
        dens = jax.random.uniform(k_o[2 * i], (), minval=rng[0], maxval=rng[1])
        put = (jax.random.uniform(k_o[2 * i + 1], tiles.shape) < dens) & (tiles == C.FLOOR)
        tiles = jnp.where(~border & put, code, tiles)

    # Doors, with the tile just inside each one kept clear (rooms always have an entrance).
    has_door = jax.random.uniform(k_d, (len(C.DOOR_TILES),)) < cfg.door_prob
    for i, (c, r) in enumerate(C.DOOR_TILES):
        ic = min(max(c, 1), C.ROOM_W - 2)
        ir = min(max(r, 1), C.ROOM_H - 2)
        tiles = tiles.at[r, c].set(jnp.where(has_door[i], C.DOOR, C.WALL))
        tiles = tiles.at[ir, ic].set(C.FLOOR)
    return tiles
