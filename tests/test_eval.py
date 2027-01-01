"""Eval harness flow: harvest seeds, then restart -> seed -> play -> score."""

from __future__ import annotations

import json

import pytest

from agent.controller import AgentController
from eval.run_eval import (
    CHEST_STEPS,
    ENDING_PRESSES,
    FRESH_STEPS,
    RETRY_S,
    Arm,
    EvalController,
    Suite,
    make_arms,
    played_seeds,
    summarize,
)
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


def test_an_interrupted_eval_counts_on(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE.replace("seeds = []", 'seeds = ["AAAA BBBB", "CCCC DDDD"]'),
                    encoding="utf-8")
    for played, count in ((0, "1/2"), (19, "20/21")):
        ec = EvalController(Suite.load(path), None, played=played)
        ec.act(raw_obs(), 1)
        ec.on_event(started("XXXX YYYY"))
        ec.on_event(started("AAAABBBB"))
        assert ec.status().startswith(f"seed {count} AAAA")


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


def _running(tmp_path, seeds='["AAAA BBBB"]', stop=99):
    path = tmp_path / "s.toml"
    path.write_text(SUITE.replace("seeds = []", f"seeds = {seeds}")
                    .replace("stop_stage = 3", f"stop_stage = {stop}"), encoding="utf-8")
    ec = EvalController(Suite.load(path), tmp_path)
    ec.act(raw_obs(), 1)
    ec.on_event(started("XXXX YYYY"))
    ec.on_event(started("AAAA BBBB"))
    ec.take_commands()
    return ec


def _at_the_chest():
    chest = {"price": 0, "var": 340, "shop": False, "sub": 0, "x": 320.0, "y": 280.0,
             "options": 0, "wait": 0}
    boss = raw_obs(mode="control", pickups=[chest])
    boss["room"] |= {"type": 5, "clear": True, "stage": 10, "idx": 0, "list_idx": 0}
    return boss


def _rows(tmp_path):
    return [json.loads(x) for x in (tmp_path / "results.jsonl").read_text().splitlines()]


def test_the_big_chest_alone_is_not_a_win(tmp_path):
    """The user's rule (12-24): a run is won when the game itself ends it."""
    ec = _running(tmp_path)
    for step in range(100):
        ec.act(_at_the_chest(), step)
    assert not ec.results and ec.state == "running"


def test_an_ending_is_a_win_recorded_once(tmp_path):
    ec = _running(tmp_path, seeds='["AAAA BBBB", "CCCC DDDD"]')
    ec.act(_at_the_chest(), 2)
    end = {"t": "event", "name": "game_end", "gameover": False}
    ec.on_event(end)
    assert [(r["outcome"], r["won"], r["win_rule"], r["stage_reached"]) for r in _rows(tmp_path)] \
        == [("success", True, "ending", 10)]              # on disk before the game goes silent
    assert ec.take_commands() == ["restart 0"]
    ec.on_stall(120.0)                                    # the cutscene and its prompts
    ec.on_event(end)
    assert len(_rows(tmp_path)) == 1 and ec.take_commands() == []
    ec.on_event(started("ZZZZ ZZZZ"))
    assert ec.take_commands() == ["seed CCCC DDDD"]       # on to the next seed
    ec.on_event(started("CCCC DDDD"))
    assert ec.state == "running" and ec.chest_steps == 0


END = {"t": "event", "name": "game_end", "gameover": False}


def _silence(ec, seconds):
    for s in range(3, seconds):
        ec.on_stall(float(s))


def test_after_a_win_space_leads_back_into_a_run(tmp_path):
    """The game goes to its title screen, where `restart` doesn't run. Outside the queue nobody
    pressed anything: two games stood still for 8.5 and 3 hours (01-01)."""
    ec = _running(tmp_path, seeds='["AAAA BBBB", "CCCC DDDD"]')
    pressed = []
    ec.press = lambda: pressed.append(1) or "pressed space"
    _silence(ec, 50)
    assert not pressed                                    # a pause in a run is the user's
    ec.act(_at_the_chest(), 2)
    ec.on_event(END)
    _silence(ec, 15)
    assert not pressed                                    # the cutscene begins
    _silence(ec, 48)
    assert len(pressed) == 5
    _silence(ec, 500)
    assert len(pressed) == ENDING_PRESSES                 # then it leaves the keyboard alone
    ec.on_event(started("ZZZZ ZZZZ"))
    ec.on_event(started("CCCC DDDD"))
    assert ec.state == "running"
    ec.act(raw_obs(mode="control"), 3)
    _silence(ec, 500)
    assert len(pressed) == ENDING_PRESSES


def test_a_win_in_the_last_run_ends_the_eval_once_the_game_is_in_a_run(tmp_path):
    for back in (True, False):
        out = tmp_path / str(back)
        out.mkdir()
        ec = _running(out)
        ec.press = lambda: "pressed space"
        ec.act(_at_the_chest(), 2)
        ec.on_event(END)
        assert len(_rows(out)) == 1 and ec.state == "leaving"
        assert ec.take_commands() == ["restart 0"]
        if back:
            ec.on_event(started("ZZZZ ZZZZ"))
        else:
            _silence(ec, 90)                              # it gives up, and the eval still ends
        assert ec.state == "done" and len(_rows(out)) == 1


def test_a_game_taken_back_after_a_win_is_left_alone(tmp_path):
    ec = _running(tmp_path, seeds='["AAAA BBBB", "CCCC DDDD"]')
    ec.press = lambda: pytest.fail("the user has the game")
    ec.user_command("finish")
    ec.act(_at_the_chest(), 2)
    ec.stopping = True
    ec.on_event(END)
    assert ec.state == "done"
    _silence(ec, 200)


def test_the_lambs_prompt_is_answered(tmp_path):
    ec = _running(tmp_path)
    pressed = []
    ec.press = lambda: pressed.append(1) or "pressed space"
    ec.suite.stop_stage = 99
    ec.on_event({"t": "event", "name": "new_level", "stage": 11})
    _silence(ec, 500)
    assert len(pressed) == 2


def test_the_chest_that_leads_on_is_not_the_end(tmp_path):
    """With the photo: on to the Chest or the Dark Room, and that floor is played."""
    ec = _running(tmp_path)
    for step in range(CHEST_STEPS - 1):
        ec.act(_at_the_chest(), step)
    ec.on_event({"t": "event", "name": "new_level", "stage": 11})
    assert ec.state == "running" and ec.stage == 11 and ec.chest_steps == 0


def test_a_chest_that_does_nothing_ends_the_run_as_not_won(tmp_path):
    ec = _running(tmp_path)
    side = raw_obs(mode="control", pickups=[])
    side["room"] |= {"type": 1, "clear": True, "stage": 10, "idx": 13, "list_idx": 20}
    step = 0
    for _ in range(100):                                  # in and out: it adds up
        for msg in (_at_the_chest(), side):
            for _ in range(20):
                if not ec.results:
                    ec.act(msg, step := step + 1)
    assert [(r["outcome"], r["won"]) for r in ec.results] == [("chest_unopened", False)]


def test_a_run_nobody_asked_for_ends_the_old_one(tmp_path):
    """Back at the menu after an ending that sent no `game_end`, a key press can start a run:
    it must not go on under the old seed."""
    ec = _running(tmp_path)
    ec.act(_at_the_chest(), 2)
    ec.on_event(started("NEWW ONEE"))
    assert [(r["seed"], r["outcome"], r["won"]) for r in ec.results] \
        == [("AAAA BBBB", "restarted", False)]


def test_asks_again_when_the_game_plays_on_instead_of_restarting(tmp_path):
    ec = _running(tmp_path, seeds='["AAAA BBBB", "CCCC DDDD"]')
    ec.on_event({"t": "event", "name": "game_end", "gameover": False})
    assert ec.take_commands() == ["restart 0"]
    ec.act(raw_obs(mode="control"), 3)
    assert ec.take_commands() == []
    ec.asked_t -= RETRY_S
    ec.act(raw_obs(mode="control"), 4)
    assert ec.take_commands() == ["restart 0"]


def test_an_ending_before_the_stop_stage_is_still_a_win(tmp_path):
    """A save without the Womb ends the run at Mom (seen 12-24)."""
    ec = _running(tmp_path, stop=10)
    ec.on_event({"t": "event", "name": "game_end", "gameover": False})
    assert [(r["outcome"], r["won"]) for r in ec.results] == [("success", True)]


def test_walking_between_two_rooms_forever_counts_as_stuck(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE.replace("seeds = []", 'seeds = ["AAAA BBBB"]'), encoding="utf-8")
    ec = EvalController(Suite.load(path), tmp_path)
    ec.act(raw_obs(), 1)
    ec.on_event(started("XXXX YYYY"))
    ec.on_event(started("AAAA BBBB"))
    for step in range(200):
        if not ec.results:
            msg = raw_obs(mode="control")
            msg["room"] |= {"clear": True, "idx": step % 2, "list_idx": step % 2}
            ec.act(msg, step)
    assert [r["outcome"] for r in ec.results] == ["stuck"]
    assert ec.results[0]["steps"] == 60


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
    assert "mixed commits" not in text and "mixed win rules" not in text
    _write_run(tmp_path / "d", [{**_row("S1", "success"), "win_rule": "ending"}])
    assert "mixed win rules" in report(base, [load_run(str(tmp_path / "d"))])


def test_permutation_test_separates_clear_differences():
    from eval.aggregate import perm_p

    assert perm_p([0.1] * 10, [0.9] * 10, n_perm=2000) < 0.01
    assert perm_p([0.1, 0.5, 0.3, 0.4], [0.2, 0.4, 0.5, 0.1], n_perm=2000) > 0.5


# ---------------------------------------------------------------- seed replay and arms

def _play(ec, seed, outcome="death"):
    """From `restarting` to the end of a run on this seed; returns the command that set it."""
    assert ec.take_commands() == ["restart 0"]
    ec.on_event(started("RAND 0001"))
    [cmd] = ec.take_commands()
    ec.on_event(started(seed))
    assert ec.state == "running"
    ec.act(raw_obs(mode="control"), 1)
    ec.on_event({"t": "event", "name": "game_end", "gameover": True})
    return cmd


def test_every_arm_plays_every_random_seed(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE + "random_seeds = 6\n", encoding="utf-8")
    arms = [Arm(n, AgentController("play"), tmp_path / n) for n in ("new", "old")]
    for a in arms:
        a.out_dir.mkdir()
    ec = EvalController(Suite.load(path), None, arms=arms)
    ec.rng.seed(1)                        # both arms go first at least once
    ec._shuffle_arms()
    ec.act(raw_obs(), 1)
    first = []
    for i in range(6):
        seed = f"SEED {i:04d}"
        first.append(ec.arm.name)
        assert _play(ec, seed).startswith("agent_seed ")
        second = ec.arm.name
        assert {first[-1], second} == {"new", "old"}
        assert _play(ec, seed) == f"seed {seed}"         # the same run again
    assert ec.state == "done" and set(first) == {"new", "old"}      # the order is shuffled
    for a in arms:
        assert played_seeds([a.out_dir]) == [f"SEED {i:04d}" for i in range(6)]
        rows = [json.loads(x) for x in (a.out_dir / "results.jsonl").read_text().splitlines()]
        assert {r["arm"] for r in rows} == {a.name}


def test_the_log_says_which_arm_played(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE.replace("seeds = []", 'seeds = ["AAAA BBBB"]'), encoding="utf-8")
    ec = EvalController(Suite.load(path), None, arms=[Arm("x", AgentController("play"), None)])
    ec.act(raw_obs(), 1)
    assert "arm" not in ec.debug()
    ec.on_event(started("RAND 0001"))
    ec.on_event(started("AAAA BBBB"))
    ec.act(raw_obs(mode="control"), 1)
    assert ec.debug()["arm"] == "x" and "mode" in ec.debug()


def test_finish_stops_after_the_current_run(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE + "random_seeds = 5\n", encoding="utf-8")
    ec = EvalController(Suite.load(path), tmp_path)
    ec.act(raw_obs(), 1)
    ec.take_commands()
    ec.on_event(started("RAND 0001"))
    ec.on_event(started("AAAA BBBB"))
    for step in range(FRESH_STEPS):
        ec.act(raw_obs(mode="control"), step)
    ec.user_command("finish")
    assert ec.state == "running"                           # it has played a while: finish it
    ec.on_event({"t": "event", "name": "game_end", "gameover": True})
    assert ec.state == "done" and len(ec.results) == 1
    assert "1" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_finish_drops_a_run_that_has_barely_begun(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE + "random_seeds = 5\n", encoding="utf-8")
    ec = EvalController(Suite.load(path), tmp_path)
    ec.act(raw_obs(), 1)
    _play(ec, "AAAA BBBB")
    assert ec.state == "restarting"                        # the next one, before anyone can type
    ec.user_command("finish")
    assert ec.state == "done" and [r["seed"] for r in ec.results] == ["AAAA BBBB"]


def test_results_say_whether_the_strategy_layer_was_on(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text(SUITE)
    for spec, label, on in (("a=scripted", "scripted", True),
                            ("b=scripted+no-abilities", "scripted-no-abilities", False),
                            ("c=scripted+weigh-explore", "scripted-weigh-explore", True)):
        [arm] = make_arms([spec], "t", tmp_path)
        arm.out_dir.mkdir()
        ec = EvalController(Suite.load(path), None, arms=[arm])
        ec._record("death")
        [row] = [json.loads(x) for x in (arm.out_dir / "results.jsonl").read_text().splitlines()]
        assert (row["low_level"], row["abilities"]) == (label, on)
        assert row["weigh_explore"] is ("weigh" in spec)
        text = (arm.out_dir / "summary.md").read_text()
        assert f"fighter (low level): {label}\n" in text
        assert f"special rooms): {'on' if on else 'off'}" in text


def test_exploring_is_only_weighed_with_the_strategy_layer(tmp_path):
    with pytest.raises(SystemExit, match="part of the abilities"):
        make_arms(["a=scripted+no-abilities+weigh-explore"], "t", tmp_path)


def test_runs_with_and_without_the_layer_are_not_pooled():
    from eval.aggregate import Run, layer_note
    from eval.suite_id import with_abilities

    def run(**kw):
        r = Run.__new__(Run)
        r.suite, r.results = None, [{"outcome": "death", **kw}]
        return r
    old, off, on = run(), run(abilities=False), run(abilities=True)
    assert with_abilities(old.results) is False
    assert layer_note([old, off]) == "" == layer_note([old], [off])
    assert "only the candidate" in layer_note([old], [on])
    with pytest.raises(ValueError):
        layer_note([old, on])


def test_played_seeds_and_arm_specs(tmp_path):
    rows = [{"seed": "AAAA BBBB", "outcome": "death"}, {"seed": "aaaabbbb", "outcome": "stuck"},
            {"seed": "CCCC DDDD", "outcome": "seed_failed"},
            {"seed": "EEEE FFFF", "outcome": "timeout"}]
    (tmp_path / "results.jsonl").write_text("\n".join(map(json.dumps, rows)))
    assert played_seeds([tmp_path]) == ["AAAA BBBB", "EEEE FFFF"]
    [arm] = make_arms(["base=scripted"], "20260101-000000", tmp_path)
    assert arm.out_dir.name == "20260101-000000-base" and arm.agent.low_level == "scripted"
    for bad in (["base"], ["a=x+wings"], ["a=scripted", "a=scripted"]):
        with pytest.raises(SystemExit):
            make_arms(bad, "t", tmp_path)
