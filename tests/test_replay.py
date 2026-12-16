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
