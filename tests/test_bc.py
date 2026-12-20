"""train/bc.py's NumPy helpers. The JAX training loop itself runs in WSL2/Linux."""

import sys

import numpy as np
import pytest

from bridge import schema as S
from train import bc


def test_importing_bc_does_not_import_jax():
    """In a fresh interpreter: in this one, other test modules (the sim's) may
    already have imported JAX where it's installed (WSL, CI)."""
    import subprocess
    from pathlib import Path
    code = "import sys, train.bc; sys.exit('jax' in sys.modules)"
    root = Path(__file__).resolve().parents[1]
    assert subprocess.run([sys.executable, "-c", code], cwd=root).returncode == 0


def test_config_overrides():
    cfg = bc.load_config(overrides=["train.lr=3e-4", "train.mirror=['x']", "data.path=foo/bar"])
    assert cfg["train"]["lr"] == 3e-4 and cfg["data"]["path"] == "foo/bar"
    assert bc.mirror_axes(cfg) == (0,)
    assert bc.load_config(overrides=["train.lr=1"])["train"]["lr"] == 1      # int for a float
    assert bc.load_config(overrides=["model.prev_action=false"])["model"]["prev_action"] is False
    for bad in ("train.lrr=1", "model.prev_action=", "model.prev_action=no", "train.epochs=abc"):
        with pytest.raises(SystemExit):
            bc.load_config(overrides=[bad])
    with pytest.raises(SystemExit):
        bc.mirror_axes(bc.load_config(overrides=["train.mirror=['z']"]))


def test_class_weights():
    labels = np.array([0] * 80 + [1] * 20)
    w = bc.class_weights(labels, 3, power=1.0)
    assert np.isclose(w[0] * 0.8, w[1] * 0.2)                 # fully balanced
    assert np.isclose((np.bincount(labels, minlength=3) / 100 * w).sum(), 1.0)
    assert w[2] == w.max()                                    # unseen class: finite
    np.testing.assert_allclose(bc.class_weights(labels, 3, power=0.0)[:2], [1, 1])


def test_mirrored_labels_balance_the_mix():
    move = np.full(10, S.MOVE.index("E"))
    both = bc._mirrored_labels(move, "move", (0, 1))
    assert len(both) == 40
    assert (both == S.MOVE.index("E")).sum() == 20 and (both == S.MOVE.index("W")).sum() == 20


def test_head_metrics():
    names = ("a", "b", "c")
    logits = np.eye(3)[[0, 0, 1, 1, 0]]
    labels = np.array([0, 0, 1, 2, 2])
    m = bc.head_metrics(logits, labels, names, train_labels=np.array([0, 0, 0, 1]))
    assert m["accuracy"] == pytest.approx(3 / 5)
    assert m["recall"] == {"a": 1.0, "b": 1.0, "c": 0.0}
    assert m["balanced_accuracy"] == pytest.approx(2 / 3)
    assert m["confusion"][2] == [1, 1, 0]
    assert m["majority_class"] == "a" and m["majority_accuracy"] == pytest.approx(2 / 5)


def test_batches_cover_and_keep_fixed_shape():
    rng = np.random.default_rng(0)
    batches = list(bc.batch_indices(10, 4, rng))
    assert [len(b) for b in batches] == [4, 4]
    assert len(set(np.concatenate(batches))) == 8


def test_change_metrics_and_prev_actions():
    names = ("a", "b")
    labels = np.array([0, 0, 1, 1])
    prev = np.array([0, 0, 0, 1])                             # one change, at index 2
    m = bc.head_metrics(np.eye(2)[[0, 0, 0, 1]], labels, names, prev=prev)
    assert m["change_rate"] == 0.25 and m["accuracy_on_change"] == 0.0
    assert m["repeat_accuracy"] == 0.75
    player = np.zeros((1, len(S.PLAYER_FEATURES)), np.float32)
    player[0, S.PLAYER_FEATURES.index("prev_move_SW")] = 1
    player[0, S.PLAYER_FEATURES.index("prev_shoot_E")] = 1
    pm, ps = bc.prev_actions({"obs/player": player})
    assert S.MOVE[pm[0]] == "SW" and S.SHOOT[ps[0]] == "E"


def test_shipped_config_model_section_is_the_arch():
    from dataclasses import fields

    from agent import policy_net as net
    cfg = bc.load_config()
    assert set(cfg["model"]) == {f.name for f in fields(net.Arch)}
    assert net.Arch.from_dict(cfg["model"]) == net.Arch()


def test_start_metrics():
    pf = S.PLAYER_FEATURES
    player = np.zeros((4, len(pf)), np.float32)
    player[3, pf.index("vx")] = 0.5                           # moving: not counted
    d = {"obs/player": player, "act/move": np.array([3, 3, 0, 0])}
    m = bc.start_metrics(np.array([3, 0, 5, 0]), d)
    assert m["still_share"] == 0.75 and m["start_rate"] == pytest.approx(2 / 3)
    assert m["start_recall"] == 0.5 and m["false_start"] == 1.0


# --------------------------------------------------------------------------- fine-tuning (M5)

def _tiny_split(n=6, source=None):
    d = {f"obs/{k}": np.zeros((n, *shape), dtype) for k, (shape, dtype) in S.OBS_SPEC.items()}
    d["act/move"] = np.array([1, 1, 0, 3, 3, 3][:n], np.int8)
    d["act/shoot"] = np.array([2, 2, 2, 0, 1, 1][:n], np.int8)
    d["mode"] = np.array([0, 0, 0, 0, 1, 0][:n], np.int8)
    if source is not None:
        d["source"] = np.array(source, np.int8)
    return d


def test_sample_weights_changes_corrections_and_wait():
    d = _tiny_split(source=[0, 1, 0, 1, 1, 0])
    # prev actions are all "none" in the zero obs: one-hots read back as index 0.
    mw, sw = bc.sample_weights(d, change_weight=2.0, correction_weight=5.0)
    assert mw.tolist() == [2, 10, 1, 10, 10, 2]          # move changed vs none, except step 3
    assert sw.tolist() == [2, 10, 2, 5, 0, 2]            # step 5 is WAIT: no shoot loss
    mw1, _ = bc.sample_weights(_tiny_split(), 1.0, 5.0)  # no source column: all demos
    assert (mw1 == 1).all()


def _policy(tmp_path, value=True):
    from agent import policy_net as net
    arch = net.Arch(vec_hidden=8, ent_hidden=4, conv=(2, 2), tile_hidden=8, trunk=(8,),
                    prev_action=True)
    params = net.init_params(arch, 3, value=value)
    path = tmp_path / "start" / "policy.npz"
    net.save(path, params, net.identity_stats(), arch, meta={"name": "start"})
    return path, params, arch


def test_resolve_init_takes_arch_stats_and_sets_value_head_aside(tmp_path):
    path, params, arch = _policy(tmp_path)
    cfg = bc.load_config(overrides=[f'train.init="{path.parent.as_posix()}"'])
    p, stats, got_arch, value, init = bc.resolve_init(cfg)
    assert got_arch == arch and init == str(path)
    assert set(value) == {"head/value/w", "head/value/b"} and not any("value" in k for k in p)
    assert cfg["model"]["trunk"] == (8,) and cfg["model"]["prev_action"] is True
    scratch = bc.load_config()
    assert bc.resolve_init(scratch)[0] is None
    with pytest.raises(SystemExit):
        bc.resolve_init(bc.load_config(overrides=["train.anchor_kl=0.5"]))


def test_fine_tune_end_to_end_keeps_value_head(tmp_path):
    """One epoch of BC from a PPO-style policy (with a value head), KL anchor on.
    JAX: runs in WSL/CI."""
    pytest.importorskip("jax")
    from agent import policy_net as net
    from train import dataset
    path, params, arch = _policy(tmp_path)
    data = {"train": {**_tiny_split(source=[0, 1, 0, 1, 1, 0]),
                      "runs": np.array(["a"]), "rooms": np.array(["a/0"]),
                      "run": np.zeros(6, np.int32), "room": np.zeros(6, np.int32),
                      "frame": np.arange(6, dtype=np.int32),
                      "schema_version": np.array(S.SCHEMA_VERSION, np.int32)}}
    data["val"] = data["train"]
    out = tmp_path / "bc"
    out.mkdir()
    for split, arrays in data.items():
        np.savez_compressed(out / f"{split}.npz", **arrays)
    assert len(dataset.load_split(out / "train.npz")["source"]) == 6
    cfg = bc.load_config(overrides=[
        f'train.init="{path.as_posix()}"', "train.anchor_kl=0.5", "train.correction_weight=3",
        "train.epochs=1", "train.batch=4", "train.warmup_steps=0",
        f'out.root="{(tmp_path / "runs").as_posix()}"'])
    run = bc.train(cfg, "ft", out)
    p2, stats2, arch2, desc = net.load(run / "policy.npz")
    assert arch2 == arch and desc["meta"]["init"] == str(path)
    np.testing.assert_array_equal(p2["head/value/w"], params["head/value/w"])
    assert any(not np.array_equal(p2[k], params[k]) for k in p2 if "value" not in k)
