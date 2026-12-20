"""eval/ledger.py: pooling real-game results per policy, and the sim/real ranking."""

import json

from eval import ledger


def _rows(d, policy, outcomes, hits, boss=None, human=0, challenges=None):
    d.mkdir(parents=True)
    ids = challenges or [f"r{i + 1:03d}" for i in range(len(outcomes))]
    boss = boss or [False] * len(outcomes)
    with open(d / "results.jsonl", "w", encoding="utf-8") as f:
        for c, o, h, b in zip(ids, outcomes, hits, boss, strict=True):
            f.write(json.dumps({"challenge": c, "outcome": o, "hits_total": h, "boss": b,
                                "low_level": policy, "player": "bot",
                                "human_steps": human}) + "\n")


def test_pool_dedupes_baseline_copies_and_skips_assisted(tmp_path):
    res, base = tmp_path / "results", tmp_path / "baselines"
    _rows(res / "20261220-100000-a", "a", ["success", "death"], [0, 4])
    _rows(base / "rooms-a" / "20261220-100000-a", "a", ["success", "death"], [0, 4])  # a copy
    _rows(res / "20261220-110000-a", "a", ["success", "empty"], [2, 0])
    _rows(res / "20261220-120000-a-takeover", "a", ["success", "success"], [0, 0], human=30)
    _rows(res / "20261220-130000-b", "b", ["timeout", "success"], [1, 1], boss=[True, False])
    dirs = ledger.result_dirs((base, res))
    assert [d.name for d in dirs].count("20261220-100000-a") == 1
    rooms, floors, skipped = ledger.pool_results(dirs)
    assert skipped == ["20261220-120000-a-takeover"] and not floors
    a = rooms[("a", "unknown: r001-r002 (2)")]
    assert a["dirs"] == ["20261220-100000-a", "20261220-110000-a"]
    st = ledger.room_stats(a["rows"])
    assert (st["n"], st["cleared"], st["deaths"]) == (3, 2, 1)         # "empty" isn't scored
    assert st["hits"] == 2.0
    b = ledger.room_stats(rooms[("b", "unknown: r001-r002 (2)")]["rows"])
    assert b["boss"] == (0, 1) and b["timeouts"] == 1


def test_kendall_tau():
    assert ledger.kendall_tau([1, 2, 3], [10, 20, 30]) == 1.0
    assert ledger.kendall_tau([1, 2, 3], [30, 20, 10]) == -1.0
    assert ledger.kendall_tau([1, 2], [1, 2]) is None


def test_sim_eval_file_feeds_the_ranking(tmp_path):
    from train import sim_eval
    rows = [("runs/a", {"clear_rate": 0.9, "hits_per_room": 0.5, "death_rate": 0.0,
                        "steps_per_room": 100.0}),
            ("runs/b", {"clear_rate": 0.5, "hits_per_room": 3.0, "death_rate": 0.2,
                        "steps_per_room": 200.0}),
            ("runs/c", {"clear_rate": 0.7, "hits_per_room": 1.5, "death_rate": 0.1,
                        "steps_per_room": 150.0})]
    sim_eval.save(rows, ["a", "b", "c"], 64, 1, [], out_dir=tmp_path / "sim_evals")
    fname, sims = ledger.latest_sim_eval(tmp_path / "sim_evals")
    assert set(sims) == {"a", "b", "c"}
    res = tmp_path / "results"
    for name, hits in (("a", [0, 1]), ("b", [5, 6]), ("c", [2, 2])):
        _rows(res / f"20261220-1{len(name)}0000-{name}", name, ["success", "success"], hits)
    rooms, floors, skipped = ledger.pool_results(ledger.result_dirs((res,)))
    md = ledger.ledger_markdown({}, rooms, floors, skipped, (fname, sims))
    assert "hits per room +1.00" in md
