import numpy as np

from bridge import schema as S
from bridge.logger import DemoLogger, load_session
from bridge.server import Bridge, PatternController
from tests.fixtures import npc, projectile, raw_obs
from tools import reencode

HELLO = {"v": S.SCHEMA_VERSION, "t": "hello"}


def _event(name, **kw):
    return {"v": S.SCHEMA_VERSION, "t": "event", "name": name, **kw}


def _record(root):
    """A session with two runs, record and control steps, and a grid change."""
    log = DemoLogger(root, session="orig", chunk_steps=4)
    b = Bridge(mode="record", controller=PatternController("random", seed=3), logger=log)
    b.handle(HELLO)
    step = 0
    for _run in range(2):
        b.handle(_event("game_started", continued=False))
        for k in range(6):
            mode = "control" if k >= 3 else "record"
            msg = raw_obs(step=step, frame=2 * k, mode=mode, human=(1 << (k % 8)),
                          npcs=[npc(3 + k, 4)], projectiles=[projectile(10, 2 + k, -5, 3)])
            if k:
                del msg["room"]["grid"]
            b.handle(msg)
            step += 1
    log.close()
    return root / "orig"


def test_reencode_reproduces_the_original_exactly(tmp_path):
    orig = _record(tmp_path)
    summary = reencode.reencode(orig, tmp_path / "again")
    assert summary["steps"] == 12 and summary["episodes"] == 2
    a, b = load_session(orig), load_session(tmp_path / "again")
    assert set(a) == set(b)
    for k in a:
        np.testing.assert_array_equal(a[k], b[k], err_msg=k)
    assert (tmp_path / "again" / "raw.jsonl.gz").exists()


def test_reencode_reports_fields_missing_from_old_recordings(tmp_path):
    log = DemoLogger(tmp_path, session="old")
    b = Bridge(logger=log)
    b.handle(HELLO)
    b.handle(raw_obs(bombs=[{"x": 300, "y": 300, "vx": 0, "vy": 0, "size": 12,
                             "var": 3, "spawner": 404}]))   # pre-v3: no age/radius_mult
    log.close()
    summary = reencode.reencode(tmp_path / "old", tmp_path / "new")
    assert summary["missing"] == {"bombs.age": 1, "bombs.radius_mult": 1}
    assert load_session(tmp_path / "new")["obs/hazards_mask"].sum() == 1


def test_cli_refuses_to_overwrite(tmp_path):
    orig = _record(tmp_path)
    reencode.main([str(orig), "--out", str(tmp_path / "x")])
    try:
        reencode.main([str(orig), "--out", str(tmp_path / "x")])
    except SystemExit as e:
        assert "exists" in str(e)
    else:
        raise AssertionError("expected SystemExit")
