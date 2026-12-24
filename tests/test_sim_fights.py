"""eval/sim_fights.py: what a hit in the sim is put down to (JAX: WSL2/Linux)."""

from __future__ import annotations

import dataclasses

import pytest

jax = pytest.importorskip("jax")
import jax.numpy as jnp  # noqa: E402

from eval.sim_fights import CAUSE_ORDER, _causes  # noqa: E402
from sim import config as C  # noqa: E402
from sim import env as E  # noqa: E402
from sim import room as R  # noqa: E402

CFG = C.SimConfig(rock_density=(0.0, 0.0), pit_density=(0.0, 0.0), poop_density=(0.0, 0.0),
                  fire_density=(0.0, 0.0), spike_density=(0.0, 0.0), n_enemies=(1, 1),
                  shape_probs=(1.0,) + (0.0,) * 7, puddle_prob=0.0, corridor_prob=0.0,
                  lake_prob=0.0, cling_prob=0.0, boss_prob=0.0, explosive_prob=0.0,
                  lob_prob=0.0, boss_lob_prob=0.0, guard_tear_hold=0.0)


def hit_by(change, cfg=CFG) -> tuple[bool, str, int]:
    """One update with him in the middle of an open room, enemies far off, after `change`."""
    s, _ = E.reset(jax.random.PRNGKey(3), cfg)
    s = s._replace(pl_pos=jnp.array([240.0, 120.0]), pl_vel=jnp.zeros(2), pl_iframes=jnp.int32(0),
                   en_pos=jnp.full_like(s.en_pos, 9999.0))
    s = change(s)
    pc, pr = R.tile_of(s.pl_pos)
    field = R.walk_field(~R.solid_masks(s.tiles)[0], pc, pr)
    after, _, hit, _, _ = E._update(s, jnp.int32(0), jnp.int32(0), jax.random.PRNGKey(0), cfg,
                                    field)
    flags, who = _causes(s, after)
    return bool(hit), CAUSE_ORDER[int(jnp.argmax(flags))], int(who)


def test_nothing_near_is_no_hit():
    assert hit_by(lambda s: s)[0] is False


def test_contact_and_its_slot():
    def change(s):
        return s._replace(en_pos=s.en_pos.at[0].set(s.pl_pos + 4.0),
                          en_under=jnp.zeros_like(s.en_under), en_ghost=jnp.zeros_like(s.en_ghost))
    assert hit_by(change) == (True, "contact", 0)


def test_a_shot_that_hit_is_gone_but_still_named():
    def change(s):
        return s._replace(pr_alive=s.pr_alive.at[2].set(True), pr_life=s.pr_life.at[2].set(50),
                          pr_pos=s.pr_pos.at[2].set(s.pl_pos + jnp.array([12.0, 0.0])),
                          pr_vel=s.pr_vel.at[2].set(jnp.array([-6.0, 0.0])),
                          pr_radius=s.pr_radius.at[2].set(C.PROJ_RADIUS))
    assert hit_by(change)[:2] == (True, "shot")


def test_a_beam_in_its_last_update():
    def change(s):
        return s._replace(lz_alive=s.lz_alive.at[0].set(True), lz_life=s.lz_life.at[0].set(1.0),
                          lz_pos=s.lz_pos.at[0].set(s.pl_pos - jnp.array([100.0, 0.0])),
                          lz_ang=s.lz_ang.at[0].set(0.0), lz_len=s.lz_len.at[0].set(300.0),
                          lz_half=s.lz_half.at[0].set(5.0))
    assert hit_by(change)[:2] == (True, "laser")


def test_a_bomb_is_what_is_left():
    def change(s):
        return s._replace(bm_alive=s.bm_alive.at[0].set(True), bm_age=s.bm_age.at[0].set(30.0),
                          bm_fuse=s.bm_fuse.at[0].set(30.0), bm_dmg=s.bm_dmg.at[0].set(1),
                          bm_pos=s.bm_pos.at[0].set(s.pl_pos + 5.0))
    assert hit_by(change)[:2] == (True, "explosion")


def test_a_lobbed_shot_that_lands_on_him_is_an_explosion():
    lobs = dataclasses.replace(CFG, lob_prob=1.0)

    def change(s):
        return s._replace(pr_alive=s.pr_alive.at[2].set(True), pr_life=s.pr_life.at[2].set(1),
                          pr_boom=s.pr_boom.at[2].set(True), pr_pos=s.pr_pos.at[2].set(s.pl_pos),
                          pr_radius=s.pr_radius.at[2].set(C.PROJ_RADIUS))
    assert hit_by(change, lobs)[:2] == (True, "explosion")
