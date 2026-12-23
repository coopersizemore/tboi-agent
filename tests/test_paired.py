"""Room-by-room comparison of room evals (eval/paired.py, eval.aggregate --vs)."""

import json

import numpy as np
import pytest

from eval import aggregate, paired


def _row(room, ok=True, hits=0, suite="rooms-wide", **kw):
    return {"seed": room, "challenge": room, "suite": suite, "goto": f"d.{room}",
            "run_seed": "AAAA BBBB", "outcome": "success" if ok else "death", "boss": False,
            "stage_reached": 3, "floors_cleared": 0, "rooms_entered": 1, "hits": {"low": hits},
            "hits_total": hits, "hits_per_room": hits, "counts": {}} | kw


def _run(path, rows):
    path.mkdir()
    (path / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return str(path)


def _cells(text, start):
    return [[c.strip() for c in line.strip("|").split("|")] for line in text.splitlines()
            if line.startswith(start)]


def test_sign_flip_matches_mcnemar_exact():
    # 8 rooms won, 1 lost, the rest tied: two-sided binomial 2 * (1 + 9) / 2^9
    d = np.array([1] * 8 + [-1] + [0] * 50)
    assert paired.sign_flip_p(d, n=100_000) == pytest.approx(20 / 512, abs=0.003)
    assert paired.sign_flip_p(np.zeros(10)) == 1.0
    assert paired.sign_flip_p(np.array([1, -1, 2, -2])) == 1.0


def test_pairing_finds_what_the_pooled_tests_miss():
    # Rooms from trivial to brutal; the candidate takes one hit fewer in a third of them.
    base = [float(i % 10) for i in range(60)]
    cand = [h - 1 if i % 3 == 0 and h else h for i, h in enumerate(base)]
    assert aggregate.perm_p(base, cand, n_perm=2000) > 0.3
    d = paired.compare(base, cand)
    assert d.p < 0.001 and d.hi < 0 and d.lo <= d.diff <= d.hi
    assert d.up == 0 and d.down == sum(a != b for a, b in zip(base, cand, strict=True))


def test_the_room_is_the_unit_not_the_trial():
    # The same three rooms played 1 or 10 times: repeats must not shrink the p-value.
    def p(repeats):
        a = paired.rooms_of([("s", [_row(f"r{i}", hits=2) for i in range(3)])] * repeats)
        b = paired.rooms_of([("s", [_row(f"r{i}", hits=1) for i in range(3)])] * repeats)
        return paired.compare([np.mean(r.hits) for r in a.values()],
                              [np.mean(r.hits) for r in b.values()]).p
    assert p(1) == p(10) == pytest.approx(0.25, abs=0.02)


def test_report_pairs_rooms_and_handles_uneven_runs(tmp_path):
    a1 = _run(tmp_path / "a1", [_row("r001", hits=4), _row("r002", False, 6, boss=True),
                                _row("r003"), _row("r009", hits=9)])
    a2 = _run(tmp_path / "a2", [_row("r001", hits=2), _row("r002", True, 4, boss=True),
                                _row("r003"), _row("r004", outcome="empty")])
    b = _run(tmp_path / "b", [_row("r001", hits=1), _row("r002", True, 5, boss=True),
                              _row("r003"), _row("r004", hits=7)])
    text = aggregate.report([aggregate.load_run(a1), aggregate.load_run(a2)],
                            [aggregate.load_run(b)])
    clears, hits = _cells(text, "| all |")
    # r004 (empty in the baseline) and r009 (missing from the candidate) are not compared
    assert clears[1:6] == ["3", "cleared", "83.3%", "100.0%", clears[5]]
    assert clears[5].startswith("+16.7 points")
    assert hits[3:5] == ["2.67", "2.00"] and hits[5].startswith("-0.67") and hits[6] == "0 / 1"
    assert "scored only in the baseline, left out: r009" in text
    assert "scored only in the candidate, left out: r004" in text
    assert _cells(text, "| r00") == [["r001", "2/2", "1/1", "3.0", "1.0"],
                                     ["r002 (boss)", "1/2", "1/1", "5.0", "5.0"]]
    assert [c[1] for c in _cells(text, "| boss |")] == ["1", "1"]
    assert "Fisher" not in text


def test_two_suites_pair_by_suite_and_id(tmp_path, capsys):
    def runs(name, wide_hits, train_hits):
        return [_run(tmp_path / f"{name}-w", [_row("r001", hits=wide_hits)]),
                _run(tmp_path / f"{name}-t", [_row("r001", hits=train_hits,
                                                   suite="rooms-wide-train")])]
    a, b = runs("a", 1, 8), runs("b", 2, 5)
    aggregate.main([*a, "--vs", *reversed(b)])
    out = capsys.readouterr().out
    assert "suite: rooms-wide + rooms-wide-train" in out
    assert "| rooms-wide-train r001 | 1/1 | 1/1 | 8.0 | 5.0 |" in out
    assert "| rooms-wide r001 | 1/1 | 1/1 | 1.0 | 2.0 |" in out
    with pytest.raises(SystemExit, match="different room suites"):
        aggregate.main([*a, "--vs", b[0]])        # the candidate lacks one suite
    with pytest.raises(SystemExit, match="different room suites"):
        aggregate.main(a)                         # pooling across suites


def test_same_id_but_another_room_is_not_paired():
    a = paired.rooms_of([("unknown", [_row("r001", goto="d.1")])])
    b = paired.rooms_of([("unknown", [_row("r001", goto="d.2")])])
    assert "nothing to pair" in paired.report(a, b)[0]
