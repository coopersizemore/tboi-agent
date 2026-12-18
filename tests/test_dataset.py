import shutil

import numpy as np

from bridge import schema as S
from bridge.logger import DemoLogger
from bridge.server import Bridge, PatternController
from tests.fixtures import npc, raw_obs
from train import dataset

PF = {n: i for i, n in enumerate(S.PLAYER_FEATURES)}
RIGHT, UP, SHOOT_LEFT = 1 << 1, 1 << 2, 1 << 4


def _event(name, **kw):
    return {"v": S.SCHEMA_VERSION, "t": "event", "name": name, **kw}


def _record(root, name="s1", mod_version="0.3.0"):
    """Two runs. Run 1: 3 combat steps, 1 wait, 1 cleared-room step (mid level),
    1 agent-controlled step, 1 timed-out step, 1 combat step. Run 2: 2 combat steps."""
    log = DemoLogger(root, session=name, chunk_steps=4)
    b = Bridge(mode="record", controller=PatternController("square"), logger=log)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello", "mod_version": mod_version})
    step = 0

    def obs(**kw):
        nonlocal step
        step += 1
        b.handle(raw_obs(step=step, frame=2 * step, **kw))

    b.handle(_event("game_started", continued=False, seed="AAAA AAAA"))
    for _ in range(3):
        obs(npcs=[npc(10, 4)], human=RIGHT | SHOOT_LEFT)            # combat
    obs(npcs=[], human=UP)                                          # wait: nothing to shoot
    obs(npcs=[], room={"clear": True}, human=UP)                    # mid level
    obs(npcs=[npc(10, 4)], mode="control")                          # the agent acted
    obs(npcs=[npc(10, 4)], human=RIGHT, timeout=True)               # timeout
    obs(npcs=[npc(10, 4)], human=RIGHT)                             # combat, prev = agent's act
    b.handle(_event("game_started", continued=False, seed="BBBB BBBB"))
    for _ in range(2):
        obs(npcs=[npc(3, 4)], human=SHOOT_LEFT)
    log.close()
    return root / name


def test_keeps_low_level_human_steps_with_labels(tmp_path):
    ss = dataset.extract_session(_record(tmp_path))
    assert ss.mod_version == "0.3.0" and ss.steps == 10
    assert ss.mode == [0, 0, 0, 1, 0, 0, 0]                         # combat x3, wait, combat x3
    assert ss.episode == [1, 1, 1, 1, 1, 2, 2]
    assert ss.dropped == {"mode_mid": 1, "agent_control": 1, "timeout": 1}
    assert ss.move[0] == S.MOVE.index("E") and ss.shoot[0] == S.SHOOT.index("W")
    assert ss.move[3] == S.MOVE.index("N") and ss.shoot[3] == 0
    # The step after the agent's turn sees the agent's action as prev (the
    # timeout step in between was a human step, so prev is that human action).
    p = ss.obs["player"][4]
    assert p[PF["prev_move_E"]] == 1


def test_prev_action_after_control_step_is_the_agents_action(tmp_path):
    log = DemoLogger(tmp_path, session="c")
    b = Bridge(mode="record", controller=PatternController("square"), logger=log)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello", "mod_version": "0.3.0"})
    b.handle(_event("game_started", continued=False))
    b.handle(raw_obs(step=0, npcs=[npc(10, 4)], mode="control"))   # square: move N, shoot N
    b.handle(raw_obs(step=1, npcs=[npc(10, 4)], human=0))
    log.close()
    ss = dataset.extract_session(tmp_path / "c")
    p = ss.obs["player"][0]
    assert p[PF["prev_move_N"]] == 1 and p[PF["prev_shoot_N"]] == 1


def test_split_by_run_never_by_frame(tmp_path):
    _record(tmp_path)
    data, summary = dataset.build(dataset.find_sessions([tmp_path]), val_pct=0.0001)
    tr, va = data["train"], data["val"]
    # The hash picks no run at this percentage, so the fallback holds one run out.
    assert len(tr["runs"]) == 1 and len(va["runs"]) == 1
    assert set(tr["runs"]) | set(va["runs"]) == {"s1/1", "s1/2"}
    assert len(tr["act/move"]) + len(va["act/move"]) == 7
    assert {len(tr["act/move"]), len(va["act/move"])} == {5, 2}    # whole runs only
    assert summary["splits"]["train"]["samples"] == len(tr["act/move"])


def test_val_assignment_is_stable_per_run():
    runs = [f"20261218-0000{i}/{e}" for i in range(5) for e in range(1, 4)]
    first = {r: dataset.is_val_run(r, 30) for r in runs}
    assert first == {r: dataset.is_val_run(r, 30) for r in reversed(runs)}
    assert 0 < sum(first.values()) < len(runs)


def test_skips_duplicate_raw_logs_and_old_mods(tmp_path):
    s1 = _record(tmp_path)
    shutil.copytree(s1, tmp_path / "s1-v5")                       # a re-encoded copy
    _record(tmp_path, name="old", mod_version="0.1.0")
    data, summary = dataset.build(dataset.find_sessions([tmp_path]))
    assert set(summary["skipped_sessions"]) == {"s1-v5", "old"}
    assert len(data["train"]["act/move"]) + len(data["val"]["act/move"]) == 7
    data, summary = dataset.build(dataset.find_sessions([tmp_path]), allow_old=True)
    assert set(summary["skipped_sessions"]) == {"s1-v5"}


def test_save_and_load_roundtrip(tmp_path):
    _record(tmp_path / "demos")
    dataset.main([str(tmp_path / "demos"), "--name", "t", "--out-root", str(tmp_path / "bc")])
    out = tmp_path / "bc" / "t"
    assert (out / "summary.md").exists() and (out / "summary.json").exists()
    with np.load(out / "train.npz") as z:
        assert z["obs/tiles"].dtype == np.uint8
    d = dataset.load_split(out / "train.npz")
    for k, (shape, dtype) in S.OBS_SPEC.items():
        assert d[f"obs/{k}"].dtype == np.dtype(dtype) and d[f"obs/{k}"].shape[1:] == shape
    assert d["obs/tiles"].max() == 1.0
    assert len(d["run"]) == len(d["act/move"]) == len(d["mode"])
