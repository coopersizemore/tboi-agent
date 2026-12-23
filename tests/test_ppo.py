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


def _gae_reference(r, v, term, trunc, boot, last, gamma, lam):
    T = len(r)
    adv = np.zeros_like(r)
    nxt_adv, nxt_v = np.zeros_like(last), last
    for t in reversed(range(T)):
        nxt = np.where(trunc[t], boot[t], nxt_v)
        delta = r[t] + gamma * nxt * (1.0 - term[t]) - v[t]
        adv[t] = delta + gamma * lam * (1.0 - np.maximum(term[t], trunc[t])) * nxt_adv
        nxt_adv, nxt_v = adv[t], v[t]
    return adv, adv + v


def test_gae_matches_a_plain_loop():
    pytest.importorskip("jax")
    import jax.numpy as jnp

    from train.ppo import gae
    rng = np.random.default_rng(0)
    r, v, boot = (rng.normal(size=(7, 3)).astype(np.float32) for _ in range(3))
    done = rng.random((7, 3)) < 0.4
    trunc = done & (rng.random((7, 3)) < 0.5)
    term = done & ~trunc
    last = rng.normal(size=3).astype(np.float32)
    adv, ret = gae(*map(jnp.asarray, (r, v, term, trunc, boot, last)), 0.9, 0.8)
    ref_adv, ref_ret = _gae_reference(r, v, term.astype(np.float32), trunc.astype(np.float32),
                                      boot, last, 0.9, 0.8)
    np.testing.assert_allclose(np.asarray(adv), ref_adv, rtol=1e-5, atol=1e-5)
    np.testing.assert_allclose(np.asarray(ret), ref_ret, rtol=1e-5, atol=1e-5)


def test_gae_bootstraps_a_time_limit_but_not_a_real_ending():
    """A room cut off by max_steps would have gone on: its last step is worth
    r + gamma * V(its next observation), not r alone. A clear or a death is final.
    Either way the next step (a fresh room) doesn't leak into it."""
    pytest.importorskip("jax")
    import jax.numpy as jnp

    from train.ppo import gae
    g, lam = 0.9, 1.0
    r = jnp.array([[0.0], [-0.1], [5.0]])          # step 1 ends an episode, step 2 is a new room
    v = jnp.array([[1.0], [2.0], [3.0]])
    boot = jnp.array([[0.0], [4.0], [0.0]])
    no, end = jnp.array([[False], [False], [False]]), jnp.array([[False], [True], [False]])
    last = jnp.array([7.0])
    cut, _ = gae(r, v, no, end, boot, last, g, lam)      # step 1 hit the time limit
    final, _ = gae(r, v, end, no, boot, last, g, lam)    # step 1 cleared or died
    np.testing.assert_allclose(float(cut[1, 0]), -0.1 + g * 4.0 - 2.0, rtol=1e-6)
    np.testing.assert_allclose(float(final[1, 0]), -0.1 - 2.0, rtol=1e-6)
    np.testing.assert_allclose(float(cut[2, 0]), float(final[2, 0]))   # new room: same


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


def test_sequence_config_only_changes_what_it_says():
    a, b = load_config(), load_config("train/configs/ppo-seq.toml")
    assert {k for k in a["sim"] if a["sim"][k] != b["sim"][k]} == {"seq_rooms", "max_steps"}
    assert {k for k in a["ppo"] if a["ppo"][k] != b["ppo"][k]} == {"gamma", "value_warmup",
                                                                    "eval_every"}
    assert a["model"] == b["model"]


def test_tiny_sequence_run_warms_up_the_value_head_only(tmp_path):
    pytest.importorskip("jax")
    from train.ppo import train
    arch = net.Arch(trunk=(32,), vec_hidden=16, ent_hidden=16, tile_hidden=16, conv=(4, 8))
    first = net.add_value_head(net.init_params(arch, 1), arch)
    net.save(tmp_path / "init.npz", first, net.identity_stats(), arch)
    seq = ["sim.seq_rooms=[2,3]", "ppo.eval_seq_envs=4", "ppo.eval_seq_rooms=2",
           "ppo.eval_seq_steps=20", f"ppo.init=\"{(tmp_path / 'init.npz').as_posix()}\"",
           f"out.root=\"{tmp_path.as_posix()}\""]
    out = train(load_config(overrides=[*TINY, *seq, "ppo.value_warmup=99"]), "tiny-seq")
    _check_export(out)
    after, *_ = net.load(out / "policy.npz")
    changed = {k for k in first if not np.array_equal(first[k], after[k])}
    assert changed == {"head/value/w", "head/value/b"}
    last = json.loads((out / "metrics.jsonl").read_text().splitlines()[-1])
    assert "eval_seq_rooms_cleared" in last and "rooms_per_seq" in last
