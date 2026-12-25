"""The gauntlet: 8 rooms on one health bar (eval/gauntlet.py, run_rooms legs)."""

import json

import pytest

from eval import gauntlet as G
from eval.catalog import Catalog
from eval.room_suite import load_holdout, write_suite
from eval.run_rooms import ROOM_DEBUG_IDX, RoomEvalController, RoomSuite
from tests.fixtures import raw_obs
from tests.test_room_eval import StubAgent, _catalog, _ev, _room


def _cat() -> Catalog:
    levels = [{"seed": seed, "stage": s, "stage_type": t, "curses": 0, "rooms":
               [_room(100 * s + 10 * k + t, stage_id=s) for k in range(8)]
               + [_room(1000 + s, rtype=5, ents=(19,), stage_id=s)]}
              for seed in ("AAAA AAAA", "BBBB BBBB") for s in range(1, 6) for t in (0, 1)]
    return Catalog(_catalog().items, levels)


def _suite(tmp_path, count=2) -> RoomSuite:
    path = tmp_path / "gauntlet.toml"
    write_suite(path, "gauntlet", "eval", 0, G.generate(_cat(), count), "x")
    return RoomSuite.load(path)


def test_generate_rises_through_the_floors(tmp_path):
    cs = G.generate(_cat(), 2)
    assert cs == G.generate(_cat(), 2) and len(cs) == 16
    g = cs[:8]
    assert [c["stage"] for c in g] == list(G.LEGS) and [c["leg"] for c in g] == list(range(1, 9))
    assert [c["boss"] for c in g] == [False, False, True, False, True, False, False, True]
    assert [len(c["items"]) for c in g] == [5, 0, 0, 2, 0, 2, 0, 0]
    items = [i for c in g for i in c["items"]]
    assert len(set(items)) == 9 and len({c["seed"] for c in g}) == 1
    floors = {c["stage"]: c["stage_type"] for c in g}
    assert all(floors[c["stage"]] == c["stage_type"] for c in g)      # a floor is one floor


def test_generate_keeps_off_held_out_rooms(tmp_path):
    path = tmp_path / "held.toml"
    held = [{"id": "x", "boss": False, "stage": 3, "stage_type": t, "seed": "ZZZZ ZZZZ",
             "goto": f"d.{300 + 10 * k + t}", "items": []} for k in range(6) for t in (0, 1)]
    write_suite(path, "held", "eval", 0, held, "x")
    cs = G.generate(_cat(), 2, 0, load_holdout([str(path)]))
    assert {c["variant"] // 10 for c in cs if c["leg"] <= 2} <= {36, 37}


def _enter(ctl, room, hearts=6):
    ctl.act(raw_obs(room=room, player={**raw_obs()["player"], "hearts": hearts}), 1)


def _leg(ctl, c, hearts, outcome="success"):
    """From `staging` through the room."""
    assert ctl.state == "staging"
    ctl.on_event(_ev("new_level", stage=c["stage"], stage_type=c["stage_type"]))
    cmds = ctl.take_commands()
    room = {"idx": ROOM_DEBUG_IDX, "variant": c["variant"], "clear": False}
    _enter(ctl, room, hearts)
    if outcome == "death":
        ctl.on_event(_ev("game_end", gameover=True))
        return cmds
    ctl.on_event(_ev("damage", amount=1, flags=0, tier="low"))
    _enter(ctl, {**room, "clear": True}, hearts - 1)
    for _ in range(20):
        if ctl.state == "next":
            ctl.act(raw_obs(), 2)
    return cmds


def _begin(ctl, c):
    assert ctl.take_commands() == ["restart 0"]
    ctl.on_event(_ev("game_started", seed="RAND 0001", continued=False))
    ctl.on_event(_ev("game_started", seed=c["seed"], continued=False))
    assert ctl.take_commands()[0] == f"seed {c['seed']}"


def test_health_carries_over_and_a_death_ends_the_gauntlet(tmp_path):
    suite = _suite(tmp_path)
    cs = suite.challenges
    ctl = RoomEvalController(suite, tmp_path, agent=StubAgent())
    ctl.act(raw_obs(), 0)
    _begin(ctl, cs[0])
    _leg(ctl, cs[0], 6)
    cmds = ctl.take_commands()                       # no restart, no seed: the run goes on
    assert len(cmds) == 1 and cmds[0].startswith(f"stage {cs[1]['stage']}")
    assert _leg(ctl, cs[1], 5) == [f"giveitem c{i}" for i in cs[1]["items"]] \
        + [f"goto {cs[1]['goto']}"]
    ctl.take_commands()
    _leg(ctl, cs[2], 4, "death")
    assert ctl.challenge["id"] == "g02-1" and ctl.state == "restarting"
    rows = [json.loads(x) for x in (tmp_path / "results.jsonl").read_text().splitlines()]
    assert [(r["leg"], r["outcome"], r["health_start"]["hearts"]) for r in rows] == [
        (1, "success", 6), (2, "success", 5), (3, "death", 4)]
    [p] = G.played(rows)["g01"]
    assert (p.cleared, p.ended) == (2, "death")


def _cleared_with_no_health(tmp_path):
    """Leg 1 is cleared by the hit that takes his last half heart (g29-6, logged 12-25)."""
    suite = _suite(tmp_path)
    ctl = RoomEvalController(suite, tmp_path, agent=StubAgent())
    ctl.act(raw_obs(), 0)
    c = suite.challenges[0]
    _begin(ctl, c)
    ctl.on_event(_ev("new_level", stage=c["stage"], stage_type=c["stage_type"]))
    room = {"idx": ROOM_DEBUG_IDX, "variant": c["variant"], "clear": False}
    ctl.act(raw_obs(room=room, player={"hearts": 1, "soul": 0}), 1)
    clear = {**room, "clear": True}
    for step in range(25):
        ctl.act(raw_obs(room=clear, player={"hearts": 0, "soul": 0}), 2 + step)
    ctl.take_commands()
    return ctl, clear


def test_dying_as_the_room_clears_is_a_death(tmp_path):
    ctl, _ = _cleared_with_no_health(tmp_path)
    assert not ctl.results
    ctl.on_event(_ev("game_end", gameover=True))
    assert [r["outcome"] for r in ctl.results] == ["death"]
    assert ctl.challenge["id"] == "g02-1" and ctl.take_commands() == ["restart 0"]


def test_revived_as_the_room_clears_goes_on(tmp_path):
    ctl, clear = _cleared_with_no_health(tmp_path)
    ctl.act(raw_obs(room=clear, player={"hearts": 2, "soul": 0}), 40)
    assert ctl.results[-1]["outcome"] == "success" and ctl.challenge["id"] == "g01-2"


def test_a_death_after_the_room_was_scored_ends_the_gauntlet_at_once(tmp_path):
    suite = _suite(tmp_path)
    c = suite.challenges[0]
    for steps in (0, 20):                            # between the rooms, or already staging
        ctl = RoomEvalController(suite, None, agent=StubAgent())
        ctl.act(raw_obs(), 0)
        _begin(ctl, c)
        ctl.on_event(_ev("new_level", stage=c["stage"], stage_type=c["stage_type"]))
        room = {"idx": ROOM_DEBUG_IDX, "variant": c["variant"], "clear": False}
        ctl.act(raw_obs(room=room), 1)
        ctl.act(raw_obs(room={**room, "clear": True}), 2)
        for _ in range(steps):
            if ctl.state == "next":
                ctl.act(raw_obs(), 3)
        assert ctl.state == ("staging" if steps else "next")
        ctl.take_commands()
        ctl.on_event(_ev("game_end", gameover=True))
        assert [r["outcome"] for r in ctl.results] == ["success", "death"]
        assert ctl.challenge["id"] == "g02-1" and ctl.take_commands() == ["restart 0"]


def test_finish_waits_for_the_end_of_the_gauntlet(tmp_path):
    suite = _suite(tmp_path)
    cs = suite.challenges
    ctl = RoomEvalController(suite, None, agent=StubAgent(), repeat=3)
    ctl.act(raw_obs(), 0)
    _begin(ctl, cs[0])
    assert ctl.user_command("finish")
    _leg(ctl, cs[0], 6)
    assert ctl.state == "staging"                    # leg 2 still gets played
    ctl.take_commands()
    _leg(ctl, cs[1], 5, "death")
    assert ctl.state == "finishing"


def _rows(g, outcomes, lost=1.0):
    return [{"gauntlet": g, "leg": i, "outcome": o, "half_hearts_lost": lost, "suite_fp": "f"}
            for i, o in enumerate(outcomes, 1)]


def test_played_leaves_out_what_the_bot_did_not_end():
    rows = (_rows("a", ["success", "setup_failed"]) + _rows("b", ["success"])
            + _rows("c", ["success", "empty", "timeout"]) + _rows("d", ["success"] * 8))
    p = G.played(rows)
    assert set(p) == {"c", "d"}
    assert (p["c"][0].cleared, p["c"][0].ended, set(p["c"][0].lost)) == (1, "timeout", {1, 3})
    assert (p["d"][0].cleared, p["d"][0].ended) == (8, "success")


def test_played_stops_at_a_death_the_eval_missed():
    rows = _rows("a", ["success"] * 3 + ["death"]) + _rows("b", ["success"] * 8)
    for r in rows:
        r |= {"health_start": {"hearts": 5, "max_hearts": 8, "soul": 0},
              "health_end": {"hearts": 5, "max_hearts": 8, "soul": 0}}
    rows[1]["health_end"] = {"hearts": 0, "max_hearts": 8, "soul": 0}
    alive = G.played(rows)["a"][0]                   # bone hearts: the run went on as it was
    rows[2]["health_start"] = {"hearts": 6, "max_hearts": 6, "soul": 0}
    p = G.played(rows)
    assert (alive.cleared, len(alive.lost)) == (3, 4)
    assert (p["a"][0].cleared, p["a"][0].ended, set(p["a"][0].lost)) == (1, "death", {1, 2})
    assert p["b"][0].cleared == 8


def test_compare_pairs_gauntlets_and_shared_legs(tmp_path):
    a = [r for i in range(20) for r in _rows(f"g{i}", ["success"] * 2 + ["death"], 1.0)]
    b = [r for i in range(20) for r in _rows(f"g{i}", ["success"] * 5 + ["death"], 0.5)]
    b[-1]["half_hearts_lost"] = 99.0                 # leg 6: the other side never got there
    for name, rows in (("a", a), ("b", b)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "results.jsonl").write_text("\n".join(map(json.dumps, rows)))
    r = G.report([tmp_path / "a"], [tmp_path / "b"])
    assert r.gauntlets == 20 and r.row("rooms").diff == 3 and r.row("rooms").p < 0.001
    assert r.row("lost").cand == 0.5 and r.row("lost").diff == -0.5
    assert "20 gauntlets" in "\n".join(G.table(r))
    (tmp_path / "b" / "results.jsonl").write_text(json.dumps({**b[0], "suite_fp": "other"}))
    with pytest.raises(SystemExit, match="different versions"):
        G.report([tmp_path / "a"], [tmp_path / "b"])


def test_the_committed_gauntlet_shares_no_room_with_other_suites():
    suite = RoomSuite.load(G.SUITES / "gauntlet.toml")
    rooms, _ = load_holdout([str(p) for p in G.HOLDOUT if p.exists()])
    assert len(suite.challenges) == G.COUNT * len(G.LEGS) and suite.purpose == "eval"
    assert not {(c["stage"], c["stage_type"], c["goto"]) for c in suite.challenges} & rooms
