"""Eval harness flow: harvest seeds, then restart -> seed -> play -> score."""

from __future__ import annotations

import json

from eval.run_eval import EvalController, Suite, summarize
from tests.fixtures import raw_obs

SUITE = """# comment kept
name = "t"
character = 0
stop_stage = 3
max_steps = 1000
room_steps = 500

# fill me
seeds = []
"""


def started(seed: str) -> dict:
    return {"t": "event", "name": "game_started", "continued": False, "seed": seed}


def test_harvest_writes_seeds(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE, encoding="utf-8")
    ec = EvalController(Suite.load(path), None, harvest=2)
    ec.act(raw_obs(), 1)
    assert ec.take_commands() == ["restart 0"]
    for seed in ("AAAA BBBB", "AAAA BBBB", "CCCC DDDD"):
        ec.on_event(started(seed))
    assert ec.state == "done"
    suite = Suite.load(path)
    assert suite.seeds == ["AAAA BBBB", "CCCC DDDD"]
    assert "# comment kept" in path.read_text(encoding="utf-8")


def test_eval_flow_scores_each_seed(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE.replace("seeds = []", 'seeds = ["AAAA BBBB", "CCCC DDDD"]'),
                    encoding="utf-8")
    suite = Suite.load(path)
    ec = EvalController(suite, tmp_path)
    ec.act(raw_obs(), 1)
    assert ec.take_commands() == ["restart 0"]
    ec.on_event(started("XXXX YYYY"))                    # the restart's random seed
    assert ec.take_commands() == ["seed AAAA BBBB"]
    ec.on_event(started("AAAABBBB"))
    assert ec.state == "running"
    ec.act(raw_obs(mode="control"), 2)
    ec.on_event({"t": "event", "name": "damage", "flags": 0, "amount": 1})
    ec.on_event({"t": "event", "name": "new_level", "stage": 2})
    ec.on_event({"t": "event", "name": "new_level", "stage": 3})
    assert ec.take_commands() == ["restart 0"]           # on to the next seed
    ec.on_event(started("ZZZZ ZZZZ"))
    ec.take_commands()
    ec.on_event(started("CCCC DDDD"))
    ec.on_event({"t": "event", "name": "game_end", "gameover": True})
    assert ec.state == "done"
    rows = [json.loads(x) for x in (tmp_path / "results.jsonl").read_text().splitlines()]
    assert [r["outcome"] for r in rows] == ["success", "death"]
    assert rows[0]["floors_cleared"] == 2 and rows[0]["hits_total"] == 1
    assert "success (reached stage 3): **1/2**" in summarize(rows, suite)
    assert (tmp_path / "summary.md").exists()


def test_eval_room_timeout_counts_as_stuck(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE.replace("seeds = []", 'seeds = ["AAAA BBBB"]')
                    .replace("room_steps = 500", "room_steps = 5"), encoding="utf-8")
    ec = EvalController(Suite.load(path), tmp_path)
    ec.act(raw_obs(), 1)
    ec.on_event(started("XXXX YYYY"))
    ec.on_event(started("AAAA BBBB"))
    for step in range(10):
        ec.act(raw_obs(mode="control"), step)
    assert ec.results[0]["outcome"] == "stuck"
