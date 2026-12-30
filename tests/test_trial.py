"""eval.trial on small synthetic sessions: each thing that can be broken, and a healthy
trial that isn't."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from eval import trial

FRIENDLY = 1 << 29


def records(seed: str, steps: list[tuple[str, bool, int]], fps: float = 30.0,
            mod: str = "0.4.2", schema: int = 8) -> list[dict]:
    """A run's log: (mode, room clear, room) per step."""
    out = [{"dir": "in", "wall": 0.0, "msg": {"t": "hello", "mod_version": mod, "v": 7}},
           {"dir": "out", "wall": 0.0, "msg": {"t": "cmd", "v": schema}},
           {"dir": "in", "wall": 0.0,
            "msg": {"t": "event", "name": "game_started", "seed": seed}}]
    for i, (mode, clear, room) in enumerate(steps):
        wall, frame = i * 2 / fps, i * 2
        out.append({"dir": "in", "wall": wall, "msg": {
            "t": "obs", "frame": frame, "player": {},
            "room": {"stage": 1, "list_idx": room, "clear": clear},
            "npcs": [{"eflags": FRIENDLY}]}})
        out.append({"dir": "out", "wall": wall, "msg": {
            "t": "act", "v": schema, "frame": frame, "dbg": {"mode": mode}}})
    return out


HEALTHY = ([("combat", False, 1)] * 400 + [("navigate", True, 1)] * 400
           + [("navigate", True, 2)] * 200)
FRIENDS = [("combat", False, 1)] * 400 + [("combat", True, 1)] * 400 + [("navigate", True, 2)] * 300


def make(root: Path, name: str, runs: list[list], *, abilities: bool = True,
         outcomes: list[str] | None = None, decisions: bool = True, **log) -> Path:
    stamp = "20260101-000000-" if name == "trial" else "20250101-000000-"
    results = root / "eval" / "results" / (stamp + name)
    session = root / "data" / "eval" / (stamp + name)
    results.mkdir(parents=True)
    session.mkdir(parents=True)
    with gzip.open(session / "raw.jsonl.gz", "wt", encoding="utf-8") as f:
        for i, steps in enumerate(runs):
            for rec in records(f"SEED {i}", steps, **log):
                f.write(json.dumps(rec) + "\n")
    rows = [{"seed": f"SEED {i}", "outcome": (outcomes or ["death"] * len(runs))[i],
             "abilities": abilities} for i in range(len(runs))]
    (results / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows),
                                           encoding="utf-8")
    if decisions:
        (session / "decisions.jsonl").write_text('{"t": "decision"}\n', encoding="utf-8")
    return results


@pytest.fixture(autouse=True)
def one_process(monkeypatch):
    walk = trial.walk_session
    monkeypatch.setattr(trial, "walk_session", lambda s: walk(s, workers=1))


def keys(problems) -> set[str]:
    return {p.key for p in problems}


def test_healthy_trial_passes(tmp_path):
    d = make(tmp_path, "trial", [HEALTHY] * 3)
    ref = make(tmp_path, "ref", [HEALTHY] * 3)
    for reference in ([], [ref]):
        assert trial.check([d], abilities=True, reference=reference,
                           mod_version="0.4.2", schema_version=8) == []


def test_friendly_npcs_fought_in_cleared_rooms(tmp_path):
    d = make(tmp_path, "trial", [HEALTHY, FRIENDS, HEALTHY])
    ref = make(tmp_path, "ref", [HEALTHY] * 3)
    for reference in ([], [ref]):
        found = trial.check([d], abilities=True, reference=reference)
        assert keys(found) == {"cleared_fight"}
        assert "SEED 1" in found[0].text and "1 of 3" in found[0].text


def test_reference_only_loosens_a_limit():
    assert trial.limit("cleared_fight", []) == trial.CLEARED_FIGHT_MAX
    assert trial.limit("cleared_fight", [{"cleared_fight": 0.0}]) == trial.CLEARED_FIGHT_MAX
    assert trial.limit("cleared_fight", [{"cleared_fight": 0.4}]) == pytest.approx(0.5)
    assert trial.limit("uncleared_fight", [{"uncleared_fight": 0.9}]) == trial.UNCLEARED_FIGHT_MIN
    assert trial.limit("uncleared_fight", [{"uncleared_fight": 0.3}]) == pytest.approx(0.2)


def test_not_fighting_and_slow_game(tmp_path):
    idle = [("navigate", False, 1)] * 700
    d = make(tmp_path, "trial", [idle] * 3, fps=15.0)
    assert keys(trial.check([d], abilities=True)) == {"uncleared_fight", "fps"}


def test_strategy_layer_off(tmp_path):
    d = make(tmp_path, "trial", [HEALTHY] * 3, abilities=False, decisions=False)
    assert keys(trial.check([d], abilities=True)) == {"abilities", "decisions"}
    assert trial.check([d], abilities=False) == []


def test_versions(tmp_path):
    d = make(tmp_path, "trial", [HEALTHY] * 3)
    found = trial.check([d], abilities=True, mod_version="0.5.0", schema_version=9)
    assert keys(found) == {"mod_version", "schema_version"}


@pytest.mark.parametrize("outcomes,expected", [
    (["stuck", "death", "death"], set()),
    (["stuck", "timeout", "death"], {"stalled"}),
    (["seed_failed", "death", "death"], {"outcome"}),
])
def test_outcomes(tmp_path, outcomes, expected):
    d = make(tmp_path, "trial", [HEALTHY] * 3, outcomes=outcomes)
    assert keys(trial.check([d], abilities=True)) == expected


def test_one_long_stay_is_chance_two_are_not(tmp_path):
    long = HEALTHY + [("navigate", True, 3)] * trial.LONG_STAY
    assert trial.check([make(tmp_path, "ref", [long, HEALTHY, HEALTHY])], abilities=True) == []
    d = make(tmp_path, "trial", [long, long, HEALTHY])
    assert keys(trial.check([d], abilities=True)) == {"long_stay"}


def test_missing_and_odd_logs_are_problems(tmp_path):
    assert keys(trial.check([tmp_path / "nothing"], abilities=True)) == {"unreadable", "no_rows"}
    d = make(tmp_path, "trial", [HEALTHY] * 3)
    log = tmp_path / "data" / "eval" / d.name / "raw.jsonl.gz"
    log.write_bytes(b"not gzip")
    assert "unreadable" in keys(trial.check([d], abilities=True))
    log.unlink()
    assert "session" in keys(trial.check([d], abilities=True))
    (d / "results.jsonl").write_text("{broken", encoding="utf-8")
    assert "unreadable" in keys(trial.check([d], abilities=True))


def test_cli_exit_code(tmp_path, capsys):
    d = make(tmp_path, "trial", [HEALTHY] * 3)
    trial.main([str(d)])
    assert "passed" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        trial.main([str(d), "--no-abilities"])
    assert e.value.code == 1
