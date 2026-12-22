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


def test_random_seed_suite_plays_fresh_seeds(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE + "random_seeds = 2\n", encoding="utf-8")
    suite = Suite.load(path)
    ec = EvalController(suite, tmp_path)
    ec.act(raw_obs(), 1)
    assert ec.take_commands() == ["restart 0"]
    ec.on_event(started("OLDD SEED"))                    # restart keeps a seeded run's seed
    cmd = ec.take_commands()
    assert len(cmd) == 1 and cmd[0].startswith("agent_seed ")
    assert 1 <= int(cmd[0].split()[1]) < 2**32
    ec.on_event(started("NEWW ONEE"))
    assert ec.state == "running" and ec.seed == "NEWW ONEE"
    ec.act(raw_obs(mode="control"), 2)
    ec.on_event({"t": "event", "name": "game_end", "gameover": True})
    assert ec.take_commands() == ["restart 0"]
    ec.on_event(started("NEWW ONEE"))                    # the restart replays the last seed
    ec.take_commands()
    ec.on_event(started("NEWW ONEE"))                    # not a fresh run: ask again
    retry = ec.take_commands()
    assert ec.state == "seeding" and retry[0].startswith("agent_seed ")
    ec.on_event(started("THRD SEED"))
    assert ec.state == "running" and ec.seed == "THRD SEED"
    ec.on_event({"t": "event", "name": "game_end", "gameover": True})
    assert ec.state == "done"
    rows = [json.loads(x) for x in (tmp_path / "results.jsonl").read_text().splitlines()]
    assert [r["seed"] for r in rows] == ["NEWW ONEE", "THRD SEED"]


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


def _write_run(path, rows, commit="abc1234"):
    path.mkdir()
    (path / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows),
                                        encoding="utf-8")
    (path / "summary.md").write_text(f"- commit `{commit}`, schema v4\n", encoding="utf-8")


def _row(seed, outcome, stage=3, rooms=10, hits=2):
    return {"seed": seed, "outcome": outcome, "stage_reached": stage,
            "floors_cleared": stage - 1, "rooms_entered": rooms, "hits": {"low": hits},
            "hits_total": hits, "hits_per_room": hits / rooms, "counts": {}}


def test_aggregate_pools_runs_and_compares(tmp_path):
    from eval.aggregate import fisher_p, load_run, report, wilson

    assert abs(fisher_p(6, 10, 2, 10) - 0.1698) < 1e-3      # textbook value
    assert fisher_p(5, 10, 5, 10) == 1.0
    lo, hi = wilson(11, 30)
    assert 0.21 < lo < 0.23 and 0.53 < hi < 0.55

    _write_run(tmp_path / "a", [_row("S1", "success"), _row("S2", "death", stage=1)])
    _write_run(tmp_path / "b", [_row("S1", "death", stage=2), _row("S2", "death", stage=1)])
    _write_run(tmp_path / "c", [_row("S1", "success"), _row("S2", "success")], commit="def5678")
    base = [load_run(str(tmp_path / "a")), load_run(str(tmp_path / "b"))]
    text = report(base)
    assert "**1/2" not in text and "**1/4 = 25%**" in text
    assert "| S1 | 1/2 |" in text and "stage 1: 2, stage 2: 1" in text
    text = report(base, [load_run(str(tmp_path / "c"))])
    assert "1/4 vs. 2/2" in text and "| S2 | 0/2 | 1/1 |" in text
    assert "mixed commits" not in text


def test_permutation_test_separates_clear_differences():
    from eval.aggregate import perm_p

    assert perm_p([0.1] * 10, [0.9] * 10, n_perm=2000) < 0.01
    assert perm_p([0.1, 0.5, 0.3, 0.4], [0.2, 0.4, 0.5, 0.1], n_perm=2000) > 0.5
