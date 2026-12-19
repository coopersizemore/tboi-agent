"""PPO trainer (train/ppo.py). Config tests run anywhere; the rest need JAX (WSL2/Linux)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from agent import policy_net as net
from sim.config import SimConfig
from train.ppo import load_config, n_updates, sim_config


def test_config_fills_sim_defaults_and_checks_overrides():
    cfg = load_config(overrides=["sim.n_enemies=[1,2]", "sim.max_steps=100",
                                 "ppo.total_steps=262144"])
    sc = sim_config(cfg["sim"])
    assert sc.n_enemies == (1, 2) and sc.max_steps == 100
    assert sc.arch_probs == SimConfig().arch_probs      # untouched default
    assert n_updates(cfg["ppo"]) == 2                   # 1024 envs x 128 steps each
    with pytest.raises(SystemExit):
        load_config(overrides=["sim.not_a_field=1"])
    with pytest.raises(SystemExit):
        load_config(overrides=["sim.max_steps=\"long\""])


def _gae_reference(r, v, d, last, gamma, lam):
    T = len(r)
    adv = np.zeros_like(r)
    nxt_adv, nxt_v = np.zeros_like(last), last
    for t in reversed(range(T)):
        nd = 1.0 - d[t]
        delta = r[t] + gamma * nxt_v * nd - v[t]
        adv[t] = delta + gamma * lam * nd * nxt_adv
        nxt_adv, nxt_v = adv[t], v[t]
    return adv, adv + v


def test_gae_matches_a_plain_loop():
    pytest.importorskip("jax")
    import jax.numpy as jnp

    from train.ppo import gae
    rng = np.random.default_rng(0)
    r = rng.normal(size=(7, 3)).astype(np.float32)
    v = rng.normal(size=(7, 3)).astype(np.float32)
    d = rng.random((7, 3)) < 0.3
    last = rng.normal(size=3).astype(np.float32)
    adv, ret = gae(jnp.asarray(r), jnp.asarray(v), jnp.asarray(d), jnp.asarray(last), 0.9, 0.8)
    ref_adv, ref_ret = _gae_reference(r, v, d.astype(np.float32), last, 0.9, 0.8)
    np.testing.assert_allclose(np.asarray(adv), ref_adv, rtol=1e-5, atol=1e-5)
    np.testing.assert_allclose(np.asarray(ret), ref_ret, rtol=1e-5, atol=1e-5)


TINY = ["ppo.n_envs=16", "ppo.n_steps=8", "ppo.total_steps=256", "ppo.minibatches=2",
        "ppo.epochs=2", "ppo.eval_every=1", "ppo.eval_envs=8", "ppo.stats_envs=8",
        "ppo.stats_steps=4", "sim.max_steps=20", "model.trunk=[32]", "model.vec_hidden=16",
        "model.ent_hidden=16", "model.tile_hidden=16", "model.conv=[4,8]"]


def _check_export(run):
    from agent.policy_numpy import NumpyPolicy
    from bridge.encode import Encoder
    from tests.fixtures import npc, raw_obs
    pol = NumpyPolicy.load(run / "policy.npz")
    assert pol.descriptor["meta"]["kind"] == "ppo"
    obs, _ = Encoder().encode(raw_obs(npcs=[npc(10, 4)]))
    move, shoot = pol.act(obs)
    assert 0 <= move < 9 and 0 <= shoot < 5
    assert (run / "best.npz").exists() and (run / "summary.md").exists()
    lines = (run / "metrics.jsonl").read_text().splitlines()
    assert len(lines) == 2 and "eval_clear_rate" in json.loads(lines[-1])


def test_tiny_run_from_scratch_exports_a_playable_policy(tmp_path):
    pytest.importorskip("jax")
    from train.ppo import train
    run = train(load_config(overrides=[*TINY, f"out.root=\"{tmp_path.as_posix()}\""]), "tiny")
    _check_export(run)
    params, *_ = net.load(run / "policy.npz")
    assert "head/value/w" in params


def test_tiny_run_from_a_bc_policy(tmp_path):
    pytest.importorskip("jax")
    from train.ppo import train
    arch = net.Arch(trunk=(32,), vec_hidden=16, ent_hidden=16, tile_hidden=16, conv=(4, 8))
    bc = tmp_path / "bc.npz"
    net.save(bc, net.init_params(arch, 1), net.identity_stats(), arch)   # no value head
    cfg = load_config(overrides=[*TINY, f"ppo.init=\"{bc.as_posix()}\"",
                                 f"out.root=\"{tmp_path.as_posix()}\""])
    _check_export(train(cfg, "tiny-bc"))
