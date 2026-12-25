from bridge.logger import DemoLogger
from bridge.schema import SCHEMA_VERSION
from bridge.server import Bridge
from tests.fixtures import npc, raw_obs
from tools import replay


def test_replay_builds_html_from_a_session(tmp_path):
    log = DemoLogger(tmp_path, session="s")
    b = Bridge(mode="record", logger=log)
    b.handle({"v": SCHEMA_VERSION, "t": "hello"})
    for step in range(5):
        msg = raw_obs(step=step, frame=2 * step, npcs=[npc(9, 4)])
        if step:
            del msg["room"]["grid"]
        b.handle(msg)
    b.handle({"v": SCHEMA_VERSION, "t": "event", "name": "damage", "amount": 1, "flags": 0})
    log.close()

    payload = replay.build(tmp_path / "s", start=1, steps=3)
    assert len(payload["frames"]) == 3 and len(payload["grids"]) == 1
    assert all(f["g"] == 0 for f in payload["frames"])      # grid carried forward
    assert payload["frames"][0]["e"][0][:2] == [2.0, 0.0]   # enemy 2 tiles right

    replay.main([str(tmp_path / "s")])
    html = (tmp_path / "s" / "replay.html").read_text(encoding="utf-8")
    assert "/*DATA*/null" not in html and '"frames"' in html


def test_replay_window_reads_only_its_chunks_and_keeps_the_grid_from_before(tmp_path):
    log = DemoLogger(tmp_path, session="s", chunk_steps=4)
    b = Bridge(mode="record", logger=log)
    b.handle({"v": SCHEMA_VERSION, "t": "hello"})
    for step in range(20):
        msg = raw_obs(step=step, frame=2 * step, npcs=[npc(9, 4)])
        if step:
            del msg["room"]["grid"]
        b.handle(msg)
        if step in (2, 10):
            b.handle({"v": SCHEMA_VERSION, "t": "event", "name": "damage", "amount": step})
    log.close()
    assert len(list((tmp_path / "s").glob("chunk_*.npz"))) == 5

    p = replay.build(tmp_path / "s", start=9, steps=6)          # across three chunks
    assert [f["f"] for f in p["frames"]] == [2 * i for i in range(9, 15)]
    assert all(f["g"] == 0 for f in p["frames"]) and len(p["grids"]) == 1
    assert [e["text"] for e in p["events"]] == ["amount=10"]
    assert len(replay.build(tmp_path / "s", start=18, steps=50)["frames"]) == 2
