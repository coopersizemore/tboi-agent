import time

import numpy as np
import pytest

from agent import policy_net as net
from agent.policy_numpy import NumpyPolicy, batch_of_one
from bridge import schema as S
from bridge.encode import Encoder
from tests.fixtures import npc, projectile, raw_obs


def _obs():
    obs, _ = Encoder().encode(raw_obs(npcs=[npc(10, 4), npc(3, 2), npc(12, 6)],
                                      projectiles=[projectile(9, 4, -3.0, 0.0)]), (0, 0))
    return obs


def _random_params(seed=0):
    """Init plus noise on the heads, so logits aren't all ~0 and differences show."""
    arch = net.Arch()
    p = net.init_params(arch, seed)
    rng = np.random.default_rng(seed)
    for k in ("head/move/w", "head/shoot/w"):
        p[k] = rng.normal(0, 0.3, p[k].shape).astype(np.float32)
    return p, net.identity_stats(), arch


def test_shapes_and_batching():
    p, st, arch = _random_params()
    one = batch_of_one(_obs())
    batch = {k: np.repeat(v, 4, axis=0) for k, v in one.items()}
    lm, ls = net.forward(p, st, batch, arch)
    assert lm.shape == (4, S.N_MOVE) and ls.shape == (4, S.N_SHOOT)
    lm1, _ = net.forward(p, st, one, arch)
    np.testing.assert_allclose(lm[2], lm1[0], rtol=1e-5, atol=1e-5)


def test_entity_sets_are_permutation_invariant_and_ignore_masked_slots():
    p, st, arch = _random_params()
    one = batch_of_one(_obs())
    base, _ = net.forward(p, st, one, arch)
    n = int(one["enemies_mask"].sum())
    assert n == 3
    perm = dict(one)
    order = np.r_[[2, 0, 1], np.arange(3, S.K_ENEMIES)]
    perm["enemies"], perm["enemies_mask"] = one["enemies"][:, order], one["enemies_mask"][:, order]
    np.testing.assert_allclose(net.forward(p, st, perm, arch)[0], base, rtol=1e-5, atol=1e-5)
    junk = dict(one)
    junk["enemies"] = one["enemies"].copy()
    junk["enemies"][:, n:] = 99.0                       # garbage in empty slots
    np.testing.assert_allclose(net.forward(p, st, junk, arch)[0], base, rtol=1e-5, atol=1e-5)
    fewer = dict(one)
    fewer["enemies_mask"] = one["enemies_mask"].copy()
    fewer["enemies_mask"][:, 0] = False                 # dropping an enemy changes the output
    assert not np.allclose(net.forward(p, st, fewer, arch)[0], base)


def test_stats_standardize_real_slots_only():
    rng = np.random.default_rng(1)
    obs = {k: rng.normal(size=(50, *s)).astype(np.float32) for k, (s, _) in S.OBS_SPEC.items()}
    obs["enemies_mask"] = np.zeros((50, S.K_ENEMIES), bool)
    obs["enemies_mask"][:, :2] = True
    obs["enemies"][:, 2:] = 1000.0                      # padding must not leak into stats
    obs["player"][:, 0] = 5.0                           # a constant feature
    st = net.compute_stats(obs)
    assert np.abs(st["enemies/mean"]).max() < 1.0
    assert st["player/std"][0] == 1.0 and st["player/mean"][0] == 5.0


def test_save_load_roundtrip_and_policy(tmp_path):
    p, st, arch = _random_params(3)
    net.save(tmp_path / "pol.npz", p, st, arch, meta={"note": "t"})
    pol = NumpyPolicy.load(tmp_path / "pol.npz")
    obs = _obs()
    want = net.forward(p, st, batch_of_one(obs), arch)
    got = pol.logits(batch_of_one(obs))
    np.testing.assert_allclose(got[0], want[0], rtol=1e-6)
    np.testing.assert_allclose(got[1], want[1], rtol=1e-6)
    move, shoot = pol.act(obs)
    assert move == int(want[0][0].argmax()) and shoot == int(want[1][0].argmax())
    assert pol.descriptor["meta"]["note"] == "t" and pol.arch == arch
    pm, ps = pol.probs(obs)
    assert abs(pm.sum() - 1) < 1e-5 and abs(ps.sum() - 1) < 1e-5


def test_load_refuses_other_schema_versions(tmp_path, monkeypatch):
    p, st, arch = _random_params()
    net.save(tmp_path / "pol.npz", p, st, arch)
    monkeypatch.setattr(S, "SCHEMA_VERSION", S.SCHEMA_VERSION + 1)
    with pytest.raises(ValueError, match="retrain"):
        net.load(tmp_path / "pol.npz")


def test_single_step_inference_is_fast():
    """The live agent has ~33 ms per decision; the policy should take well under 1 ms."""
    pol = NumpyPolicy(*_random_params())
    obs = _obs()
    pol.act(obs)
    t0 = time.perf_counter()
    for _ in range(50):
        pol.act(obs)
    ms = (time.perf_counter() - t0) / 50 * 1000
    assert ms < 3.0, f"{ms:.2f} ms per step"


def test_prev_action_off_ignores_the_previous_action():
    p, st, _ = _random_params()
    arch = net.Arch(prev_action=False)
    a = batch_of_one(Encoder().encode(raw_obs(npcs=[npc(10, 4)]), (S.MOVE.index("E"), 2))[0])
    b = batch_of_one(Encoder().encode(raw_obs(npcs=[npc(10, 4)]), (S.MOVE.index("W"), 4))[0])
    assert not np.array_equal(a["player"], b["player"])
    np.testing.assert_allclose(net.forward(p, st, a, arch)[0], net.forward(p, st, b, arch)[0])
    on = net.Arch(prev_action=True)
    assert not np.allclose(net.forward(p, st, a, on)[0], net.forward(p, st, b, on)[0])


def _scene(pvx, pvy):
    """Enemies/projectiles with fixed *absolute* velocities; only the player's velocity varies."""
    return raw_obs(player={"vx": pvx, "vy": pvy},
                   npcs=[npc(10, 4, vx=1.0, vy=0.0), npc(3, 2, vx=0.0, vy=0.0)],
                   projectiles=[projectile(9, 4, -3.0, 0.5), projectile(4, 6, 0.0, -2.0)])


def test_self_motion_off_removes_every_trace_of_the_players_movement():
    p, st, _ = _random_params()
    arch = net.Arch(self_motion=False)
    moving = batch_of_one(Encoder().encode(_scene(2.0, -1.0), (S.MOVE.index("E"), 2))[0])
    still = batch_of_one(Encoder().encode(_scene(0.0, 0.0), (0, 0))[0])
    # The encoder's relative velocities differ (the player moves)...
    assert not np.allclose(moving["enemies"], still["enemies"])
    # ...but the network sees the same absolute scene, tca/dca as if standing still.
    a, b = net.preprocess(moving, arch), net.preprocess(still, arch)
    for k in ("enemies", "projectiles", "player"):
        np.testing.assert_allclose(a[k], b[k], atol=1e-5, err_msg=k)
    np.testing.assert_allclose(net.forward(p, st, moving, arch)[0],
                               net.forward(p, st, still, arch)[0], rtol=1e-5, atol=1e-6)
    # With self-motion on, the player's movement changes the output.
    assert not np.allclose(net.forward(p, st, moving, net.Arch())[0],
                           net.forward(p, st, still, net.Arch())[0])


def test_old_policies_without_self_motion_key_still_load(tmp_path):
    import json
    p, st, _ = _random_params()
    net.save(tmp_path / "old.npz", p, st, net.Arch(prev_action=False))
    with np.load(tmp_path / "old.npz") as z:
        arrays = {k: z[k] for k in z.files}
    desc = json.loads(str(arrays["descriptor"]))
    del desc["arch"]["self_motion"]
    arrays["descriptor"] = np.array(json.dumps(desc))
    np.savez(tmp_path / "old.npz", **arrays)
    _, _, arch, _ = net.load(tmp_path / "old.npz")
    assert arch.self_motion and not arch.prev_action


def test_value_head_is_optional_and_shares_the_trunk(tmp_path):
    arch = net.Arch()
    p = net.init_params(arch, 0, value=True)
    assert p["head/value/w"].shape == (arch.trunk[-1], 1)
    st = net.identity_stats()
    one = batch_of_one(_obs())
    lm, ls, v = net.forward_value(p, st, one, arch)
    assert v.shape == (1,)
    lm2, ls2 = net.forward(p, st, one, arch)
    np.testing.assert_array_equal(lm, lm2)
    # BC exports have no value head: they still load, and get one for PPO.
    bc = net.init_params(arch, 0)
    assert "head/value/w" not in bc
    net.save(tmp_path / "bc.npz", bc, st, arch)
    loaded, *_ = net.load(tmp_path / "bc.npz")
    withv = net.add_value_head(loaded, arch)
    assert withv["head/value/w"].shape == (arch.trunk[-1], 1)
    np.testing.assert_array_equal(net.forward(withv, st, one, arch)[0],
                                  net.forward(loaded, st, one, arch)[0])
    net.save(tmp_path / "ppo.npz", withv, st, arch)
    again, *_ = net.load(tmp_path / "ppo.npz")
    assert "head/value/w" in again


@pytest.mark.parametrize("version", [6, 7, 8])
def test_older_schema_policy_is_upgraded_and_computes_the_same(tmp_path, monkeypatch, version):
    """A policy from an older schema computes on today's observation exactly what it computed
    on its own: every feature appended since, in any group, has zero weight."""
    groups = {"player": "PLAYER_FEATURES", "enemies": "ENEMY_FEATURES",
              "hazards": "HAZARD_FEATURES", "tiles": "TILE_CHANNELS"}
    keep = {}
    for k, name in groups.items():
        n = sum(len(S.FEATURES_ADDED[v].get(k, ())) for v in range(version + 1,
                                                                 S.SCHEMA_VERSION + 1))
        keep[k] = len(getattr(S, name)) - n
    one = batch_of_one(_obs())
    rng = np.random.default_rng(0)
    for k in keep:                                       # every new feature nonzero
        one[k] = rng.random(one[k].shape).astype(np.float32)
    one["enemies_mask"][:, :3] = one["hazards_mask"][:, :3] = True
    old_one = {k: v[..., :keep[k]] if k in keep else v for k, v in one.items()}

    with monkeypatch.context() as m:                     # the code as it was
        for k, name in groups.items():
            m.setattr(S, name, getattr(S, name)[:keep[k]])
            shape, dtype = S.OBS_SPEC[k]
            m.setitem(S.OBS_SPEC, k, ((*shape[:-1], keep[k]), dtype))
        m.setattr(net, "_NO_PREV", net._NO_PREV[:keep["player"]])
        m.setattr(net, "_NO_SELF_MOTION", net._NO_SELF_MOTION[:keep["player"]])
        m.setattr(S, "SCHEMA_VERSION", version)
        p, st, arch = _random_params(3)
        net.save(tmp_path / "old.npz", p, st, arch)
        want = net.forward(p, st, old_one, arch)
    p2, st2, arch2, desc = net.load(tmp_path / "old.npz")
    assert desc["upgraded_from"] == version
    for a, b in zip(net.forward(p2, st2, one, arch2), want, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-5)


def test_unloadable_schema_is_refused(tmp_path, monkeypatch):
    p, st, arch = _random_params()
    monkeypatch.setattr(S, "SCHEMA_VERSION", 5)
    net.save(tmp_path / "v5.npz", p, st, arch)
    monkeypatch.undo()
    with pytest.raises(ValueError, match="retrain"):
        net.load(tmp_path / "v5.npz")
