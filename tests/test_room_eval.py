"""Room eval: catalog pools, suite generation, and the challenge state machine."""

from __future__ import annotations

import json

from bridge.server import Bridge, Controller
from eval.catalog import ITEM_ACTIVE, Catalog, CatalogController
from eval.room_suite import draw_items, generate, generate_full, load_holdout, room_key, write_suite
from eval.run_rooms import ROOM_DEBUG_IDX, RoomEvalController, RoomSuite
from tests.fixtures import grid_1x1, npc, raw_obs


def _room(variant: int, rtype: int = 1, ents=(10,), stage_id: int = 1, **kw) -> dict:
    return {"type": rtype, "variant": variant, "subtype": 0, "shape": 1, "stage_id": stage_id,
            "difficulty": 5, "name": f"room {variant}", "ents": list(ents), **kw}


def _catalog() -> Catalog:
    levels = []
    for i, (stage, stage_id) in enumerate([(1, 1), (3, 4), (5, 7)] * 3):
        seed = f"SEED {i:04d}"
        levels.append({"seed": seed, "stage": stage, "stage_type": 0, "curses": 0, "rooms": [
            _room(100 + 10 * i, stage_id=stage_id),
            _room(101 + 10 * i, ents=(5, 1000, 33), stage_id=stage_id),     # no enemies
            _room(1000 + i, rtype=5, ents=(19,), stage_id=0 if i % 2 else stage_id),
            _room(5, rtype=2, stage_id=0),                                  # shop: ignored
        ]})
    levels.append({"seed": "CURS EDXX", "stage": 1, "stage_type": 0, "curses": 1,
                   "rooms": [_room(999)]})
    levels.append({"seed": "ALTS TAGE", "stage": 1, "stage_type": 1, "curses": 0,
                   "rooms": [_room(998, stage_id=2)]})
    items = [{"id": i, "type": 1, "hidden": False, "quality": 1, "name": f"#I{i}"}
             for i in range(1, 40)]
    items += [{"id": 40 + i, "type": ITEM_ACTIVE, "hidden": False, "quality": 1, "name": f"#A{i}"}
              for i in range(10)]
    items += [{"id": 44, "type": ITEM_ACTIVE, "hidden": False},              # TELEPORT: excluded
              {"id": 118, "type": 1, "hidden": False},                       # BRIMSTONE: blocklist
              {"id": 60, "type": 1, "hidden": True},
              {"id": 61, "type": 1, "hidden": False, "quest": True},
              {"id": 62, "type": 2, "hidden": False}]                        # trinket type
    return Catalog(items, levels)


# --------------------------------------------------------------------------- catalog

def test_room_pools_filter_enemies_stage_type_and_build_goto():
    cat = _catalog()
    normal = cat.rooms(1, boss=False)
    assert {r.variant for r in normal} == {100, 130, 160, 999}   # no empty, no alt stage
    assert all(r.goto == f"d.{r.variant}" for r in normal)
    bosses = {r.variant: r.goto for r in cat.rooms(1, boss=True)}
    assert bosses == {1000: "x.boss.1000", 1003: "s.boss.1003", 1006: "x.boss.1006"}
    assert cat.seeds(1) == ["SEED 0000", "SEED 0003", "SEED 0006"]   # cursed one dropped


def test_item_pool_excludes_hidden_quest_blocklisted_and_breaking_items():
    ids = {int(it["id"]) for it in _catalog().item_pool()}
    assert not ids & {44, 118, 60, 61, 62}
    assert {1, 39, 40, 49} <= ids
    assert 118 in {int(it["id"]) for it in _catalog().item_pool(use_blocklist=False)}


def test_draw_items_at_most_one_active():
    import random
    pool = _catalog().item_pool()
    for seed in range(50):
        items = draw_items(random.Random(seed), pool, 6)
        assert len({it["id"] for it in items}) == 6
        assert sum(int(it["type"]) == ITEM_ACTIVE for it in items) <= 1


# --------------------------------------------------------------------------- suite

def test_generate_bosses_items_and_determinism(tmp_path):
    cat = _catalog()
    a = generate(cat, 20, rng_seed=3)
    assert a == generate(cat, 20, rng_seed=3)
    assert a != generate(cat, 20, rng_seed=4)
    assert [c["boss"] for c in a] == [i % 5 == 0 for i in range(1, 21)]
    for c in a:
        assert len(c["items"]) == 2 * c["depth"]
        assert c["stage"] == {1: 1, 2: 3, 3: 5}[c["depth"]]
        assert c["goto"].startswith(("s.boss.", "x.boss.") if c["boss"] else "d.")
    path = tmp_path / "s.toml"
    write_suite(path, "s", "eval", 3, a, "cat.json")
    suite = RoomSuite.load(path)
    assert suite.purpose == "eval" and suite.challenges == a


def test_holdout_rooms_and_seeds_are_not_reused(tmp_path):
    cat = _catalog()
    ev = generate(cat, 10, rng_seed=0)
    path = tmp_path / "rooms.toml"
    write_suite(path, "rooms", "eval", 0, ev, "cat.json")
    held_rooms, held_seeds = load_holdout([str(path)])
    try:
        tr = generate(cat, 10, rng_seed=1, holdout=(held_rooms, held_seeds))
    except ValueError:
        return    # the tiny fixture catalog can run out: that is the point of the check
    assert not {room_key(c) for c in tr} & held_rooms
    assert not {c["seed"] for c in tr} & held_seeds


# --------------------------------------------------------------------------- runner

class StubAgent(Controller):
    def __init__(self):
        self.acts = 0
        self.resets = 0

    def act(self, msg, step):
        self.acts += 1
        return 3, 2

    def reset(self):
        self.resets += 1


def _suite(n: int = 2) -> RoomSuite:
    cs = [{"id": f"r{i:03d}", "boss": False, "depth": 2, "stage": 3, "seed": "ABCD EFGH",
           "goto": "d.123", "room_type": 1, "variant": 123, "shape": 1, "items": [1, 2, 3, 4]}
          for i in range(1, n + 1)]
    return RoomSuite(None, "t", "eval", 0, room_steps=100, boss_steps=200, enter_steps=50,
                     challenges=cs)


def _ev(name, **kw):
    return {"t": "event", "name": name, **kw}


def _setup(ctl: RoomEvalController, control: bool = True) -> list:
    step = ctl.act if control else (lambda m, s=0: ctl.observe(m))
    step(raw_obs(), 0)
    cmds = ctl.take_commands()
    ctl.on_event(_ev("game_started", seed="RAND 0000", continued=False))
    cmds += ctl.take_commands()
    ctl.on_event(_ev("new_level", stage=1))             # the seed restart's own floor: ignored
    ctl.on_event(_ev("game_started", seed="ABCD EFGH", continued=False))
    cmds += ctl.take_commands()
    ctl.on_event(_ev("new_level", stage=3))
    cmds += ctl.take_commands()
    return cmds


def test_challenge_setup_then_success_then_next_starts():
    agent = StubAgent()
    ctl = RoomEvalController(_suite(), None, agent=agent)
    assert _setup(ctl) == ["restart 0", "seed ABCD EFGH", "stage 3",
                           "giveitem c1", "giveitem c2", "giveitem c3", "giveitem c4", "goto d.123"]
    assert ctl.state == "entering"
    assert ctl.act(raw_obs(), 1) == (0, 0)              # still in the start room
    debug = {"room": {"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}}
    assert ctl.act(raw_obs(**debug), 2) == (3, 2)       # the agent plays
    assert ctl.state == "running" and agent.resets == 1
    ctl.on_event(_ev("damage", amount=1, flags=0, tier="low"))
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": True}), 3)
    r = ctl.results[-1]
    assert r["outcome"] == "success" and r["hits_total"] == 1 and r["variant_ok"]
    assert r["seed"] == "r001" and r["control_steps"] == 2
    for _ in range(20):
        ctl.act(raw_obs(), 4)
    assert ctl.state == "restarting" and ctl.index == 1
    assert ctl.take_commands() == ["restart 0"]


def test_boss_win_restarts_at_once_before_an_ending_can_pause_the_game():
    suite = _suite()
    suite.challenges[0]["boss"] = True
    ctl = RoomEvalController(suite, None, agent=StubAgent())
    _setup(ctl)
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": True}), 2)
    assert ctl.results[-1]["outcome"] == "success"
    assert ctl.state == "restarting" and ctl.take_commands() == ["restart 0"]


def test_trapdoor_boss_walks_into_the_hole_and_scores_the_room_below():
    # Mother (Corpse II): the boss room is clear and empty, the fight is through a trapdoor.
    suite = _suite()
    suite.challenges[0]["boss"] = True
    agent = StubAgent()
    ctl = RoomEvalController(suite, None, agent=agent)
    _setup(ctl)
    hole = {"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": True,
            "grid": grid_1x1({(10, 4): (17, 1, 0)})}
    for step in range(10):                       # longer than the empty-room wait
        assert ctl.act(raw_obs(room=hole), step) == (3, 0)   # E, toward the hole; no agent
    assert ctl.state == "running" and agent.acts == 0
    below = {"idx": 130, "variant": 6000, "clear": True}
    for step in range(20):                       # the boss takes a moment to show up
        ctl.act(raw_obs(room=below), 10 + step)
    assert ctl.state == "running" and agent.resets == 2
    ctl.act(raw_obs(room={**below, "clear": False}), 30)
    assert ctl.act(raw_obs(room={**below, "clear": False}), 31) == (3, 2)   # the agent fights
    ctl.act(raw_obs(room=below), 32)
    assert ctl.results[-1]["outcome"] == "success"


def test_trapdoor_in_a_normal_room_is_still_empty():
    ctl = RoomEvalController(_suite(), None, agent=StubAgent())
    _setup(ctl)
    hole = {"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": True,
            "grid": grid_1x1({(10, 4): (17, 1, 0)})}
    for step in range(6):
        ctl.act(raw_obs(room=hole), step)
    assert ctl.results[-1]["outcome"] == "empty"


def test_death_moves_on_at_once_and_suite_finishes(tmp_path):
    ctl = RoomEvalController(_suite(1), tmp_path, agent=StubAgent())
    _setup(ctl)
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
    ctl.on_event(_ev("game_end", gameover=True))
    assert ctl.results[-1]["outcome"] == "death"
    assert ctl.state == "finishing"
    assert (tmp_path / "summary.md").exists() and (tmp_path / "results.jsonl").exists()
    ctl.on_event(_ev("game_started", seed="RAND 0001", continued=False))
    assert ctl.state == "done"


def test_a_death_just_after_the_win_does_not_wait_on_the_death_screen():
    ctl = RoomEvalController(_suite(), None, agent=StubAgent())
    _setup(ctl)
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": True}), 2)
    assert ctl.state == "next"
    ctl.take_commands()
    ctl.on_event(_ev("game_end", gameover=True))
    assert [r["outcome"] for r in ctl.results] == ["success"]    # the win stands
    assert ctl.state == "restarting" and ctl.take_commands() == ["restart 0"]


def test_death_on_the_last_challenge_restarts_the_game_for_the_next_eval(capsys):
    ctl = RoomEvalController(_suite(1), None, agent=StubAgent())
    bridge = Bridge(mode="control", controller=ctl)
    _setup(ctl)
    bridge.handle(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}))
    replies, _ = bridge.handle(_ev("game_end", gameover=True))   # obs stop after this
    assert [r["args"] for r in replies if r["name"] == "exec"] == [{"command": "restart 0"}]
    # A queue sends `quit` on "finished": that closed the socket before the mod read the
    # restart (v15, logged). So it waits for the new run.
    assert ctl.state == "finishing" and "room eval finished" not in capsys.readouterr().out
    bridge.on_stall(3.0)                                         # death screen, then...
    bridge.handle(_ev("game_started", seed="RAND 0001", continued=False))
    assert ctl.state == "done" and "room eval finished" in capsys.readouterr().out


def test_finishing_resends_the_restart_then_gives_up(capsys):
    ctl = RoomEvalController(_suite(1), None, agent=StubAgent())
    bridge = Bridge(mode="control", controller=ctl)
    _setup(ctl)
    bridge.handle(_ev("game_end", gameover=True))
    bridge.on_stall(3.0)
    assert not bridge.take_pending()                             # too soon to resend
    for _ in range(2):
        ctl.finish_t -= 10
        bridge.on_stall(13.0)
        assert [c["args"] for c in bridge.take_pending()] == [{"command": "restart 0"}]
    ctl.finish_t -= 10
    bridge.on_stall(23.0)
    assert ctl.state == "done" and not bridge.take_pending()
    assert "didn't restart" in capsys.readouterr().out


def test_an_eval_started_on_the_death_screen_restarts_the_game():
    # The previous eval left the game on the death screen: the mod connects (hello) but
    # sends no obs, so the first challenge starts from the stall.
    ctl = RoomEvalController(_suite(1), None, agent=StubAgent())
    bridge = Bridge(mode="control", controller=ctl)
    bridge.handle({"v": 6, "t": "hello"})
    bridge.take_pending()
    bridge.on_stall(1.0)
    assert ctl.state == "init" and not bridge.take_pending()
    bridge.on_stall(2.5)
    assert ctl.state == "restarting"
    assert [c["args"] for c in bridge.take_pending()] == [{"command": "restart 0"}]


def test_empty_room_timeout_and_left():
    ctl = RoomEvalController(_suite(3), None, agent=StubAgent())
    _setup(ctl)
    for _ in range(6):
        ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": True}), 1)
    assert ctl.results[-1]["outcome"] == "empty"
    ctl.user_command("skip")                             # don't wait between challenges
    _setup(ctl)
    for _ in range(101):
        ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
    assert ctl.results[-1]["outcome"] == "timeout"
    ctl.user_command("skip")
    _setup(ctl)
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
    ctl.act(raw_obs(room={"idx": 50, "clear": False}), 2)
    assert ctl.results[-1]["outcome"] == "left"


def test_human_mode_through_the_bridge_records_and_retries():
    agent = StubAgent()
    ctl = RoomEvalController(_suite(), None, player="human", agent=agent)
    bridge = Bridge(mode="record", controller=ctl)
    replies, _ = bridge.handle(raw_obs())               # record mode: observe(), no act
    assert ctl.state == "restarting" and agent.acts == 0
    assert [r["args"] for r in replies if r["name"] == "exec"] == [{"command": "restart 0"}]
    ctl.on_event(_ev("game_started", seed="X", continued=False))
    ctl.on_event(_ev("game_started", seed="ABCD EFGH", continued=False))
    ctl.on_event(_ev("new_level", stage=3))
    bridge.handle(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}))
    assert ctl.state == "running" and ctl.human_steps == 1 and agent.acts == 0
    assert "F7" in ctl.HOTKEYS
    ctl.user_command("retry")
    assert ctl.results[-1]["outcome"] == "retried" and ctl.index == 0
    assert ctl.state == "restarting"


def test_setup_failed_when_goto_never_lands():
    ctl = RoomEvalController(_suite(), None, agent=StubAgent())
    _setup(ctl)
    for _ in range(51):
        ctl.act(raw_obs(), 1)
    assert ctl.results[-1]["outcome"] == "setup_failed" and ctl.index == 1


# --------------------------------------------------------------------------- harvest

def test_catalog_controller_harvests_three_floors_per_run(tmp_path):
    path = tmp_path / "cat.json"
    ctl = CatalogController(Catalog(), runs=1, path=path)
    bridge = Bridge(mode="control", controller=ctl)
    replies, _ = bridge.handle(raw_obs(mode="control"))
    assert [m["args"] for m in replies if m.get("name") == "exec"] == [{"command": "restart 0"}]
    ctl.on_event(_ev("game_started", seed="AAAA BBBB", continued=False))
    cmds = ctl.take_commands()
    assert cmds == [{"name": "catalog", "args": {"what": "items"}}, "stage 1"]
    ctl.on_event(_ev("catalog_items", first=1, last=2, done=True,
                     items=[{"id": 1, "type": 1}, {"id": 2, "type": 3}]))
    for stage in (1, 3, 5):
        ctl.on_event(_ev("new_level", stage=stage))
        assert ctl.take_commands() == [{"name": "catalog", "args": {"what": "rooms"}}]
        ctl.on_event(_ev("catalog_rooms", seed="AAAA BBBB", stage=stage, stage_type=0, curses=0,
                         rooms=[_room(7)]))
        nxt = ctl.take_commands()
        assert nxt == ([f"stage {stage + 2}"] if stage < 5 else [])
    assert ctl.state == "done"
    cat = Catalog.load(path)
    assert len(cat.items) == 2 and len(cat.levels) == 3
    assert [r.variant for r in cat.rooms(2, boss=False)] == [7]


def test_bridge_sends_dict_commands_as_mod_commands():
    class C(Controller):
        def take_commands(self):
            return [{"name": "catalog", "args": {"what": "rooms"}}, "stage 3"]
    bridge = Bridge(mode="record", controller=C())
    msgs, _ = bridge.handle(_ev("hotkey_none"))
    assert [(m["name"], m["args"]) for m in msgs] == [
        ("catalog", {"what": "rooms"}), ("exec", {"command": "stage 3"})]


def test_perf_table_skips_restarts():
    from tools.perf import table
    rows = [{"wall": i / 15, "frame": 2 * i, "render_max_ms": 20.0, "slow": 0, "lua_ms": 1.0,
             "mode": "record"} for i in range(30)]
    rows += [{"wall": 2.0 + i / 7.5, "frame": 2 * i, "render_max_ms": 35.0, "slow": 4,
              "lua_ms": 1.0, "mode": "record"} for i in range(30)]   # restart, half speed
    t = table(rows, bucket_s=2.0)
    assert round(t[0]["fps"]) == 30 and round(t[1]["fps"]) == 15
    assert t[1]["slow_per_obs"] == 4


def test_aggregate_skips_unscored_room_outcomes(tmp_path):
    from eval.aggregate import load_run, report
    base = {"hits": {}, "hits_total": 0, "hits_per_room": 0, "rooms_entered": 1,
            "floors_cleared": 0, "stage_reached": 1, "counts": {}}
    rows = [base | {"seed": "r001", "outcome": "success"},
            base | {"seed": "r002", "outcome": "empty"},
            base | {"seed": "r003", "outcome": "death"}]
    (tmp_path / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    run = load_run(str(tmp_path))
    text = report([run])
    assert "**1/2 = 50%**" in text and "not scored: empty 1" in text and "r002" not in text


def test_repeat_plays_the_suite_again_into_a_new_results_dir(tmp_path, capsys):
    from eval.run_rooms import new_results_dir
    first = new_results_dir("-bot", root=tmp_path)
    assert "-p8125-bot" in new_results_dir("-bot", root=tmp_path / "b", port=8125).name
    ctl = RoomEvalController(_suite(1), first, agent=StubAgent(), repeat=3,
                             new_out_dir=lambda: new_results_dir("-bot", root=tmp_path))
    for run in (1, 2, 3):
        _setup(ctl)
        assert ctl.run == run and f"run {run}/3" in ctl.status()
        ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
        ctl.on_event(_ev("game_end", gameover=True))
        if run < 3:
            assert ctl.state == "restarting" and ctl.index == 0 and ctl.results == []
    assert ctl.state == "finishing"
    ctl.on_event(_ev("game_started", seed="RAND 0001", continued=False))
    assert ctl.state == "done" and "3 runs" in ctl.status()
    dirs = ctl.out_dirs
    assert len(dirs) == 3 and len(set(dirs)) == 3           # unique even within one second
    for run, d in enumerate(dirs, 1):
        rows = (d / "results.jsonl").read_text().splitlines()
        assert len(rows) == 1 and f'"run": {run}' in rows[0]
        assert (d / "summary.md").exists()
    out = capsys.readouterr().out
    assert "python -m eval.aggregate " + " ".join(d.as_posix() for d in dirs) in out


def test_repeat_one_is_unchanged(tmp_path):
    ctl = RoomEvalController(_suite(1), tmp_path, agent=StubAgent())
    _setup(ctl)
    assert "run " not in ctl.status().split("|")[0]
    ctl.act(raw_obs(room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}), 1)
    ctl.on_event(_ev("game_end", gameover=True))
    ctl.on_event(_ev("game_started", seed="RAND 0001", continued=False))
    assert ctl.state == "done" and ctl.out_dirs == [tmp_path]


# --------------------------------------------------------------------------- full-run floors

def _full_catalog() -> Catalog:
    from eval.catalog import FULL_FLOORS
    cat = _catalog()
    for i, (stage, stype) in enumerate(FULL_FLOORS):
        cat.levels.append({"seed": f"FULL {i:04d}", "stage": stage, "stage_type": stype,
                           "curses": 0, "rooms": [
                               _room(2000 + i, stage_id=10 + i),
                               _room(2000 + i, rtype=5, ents=(19,), stage_id=0)]})
    return cat


def test_stage_command_letters_and_chapters():
    from eval.catalog import chapter, stage_command
    assert [stage_command(1), stage_command(1, 1), stage_command(3, 4), stage_command(5, 5),
            stage_command(10, 1)] == ["stage 1", "stage 1a", "stage 3c", "stage 5d", "stage 10a"]
    assert [chapter(s) for s in range(1, 12)] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6]


def test_generate_full_spreads_challenges_over_chapters_and_floors():
    from eval.catalog import chapter
    cat = _full_catalog()
    cs = generate_full(cat, 60, rng_seed=0)
    assert cs == generate_full(cat, 60, rng_seed=0)
    assert [c["depth"] for c in cs] == [(i % 6) + 1 for i in range(60)]
    assert sum(c["boss"] for c in cs) == 12
    assert {c["depth"] for c in cs if c["boss"]} == set(range(1, 7))
    for c in cs:
        assert chapter(c["stage"]) == c["depth"] and len(c["items"]) == 2 * c["depth"]
    assert any(c["stage_type"] for c in cs)                         # alt floors drawn too
    # a holdout on the same goto but another floor is a different room
    held = {(c["stage"], c["stage_type"], c["goto"]) for c in cs}
    tr = generate_full(cat, 30, rng_seed=1, holdout=(held, set()))
    assert not {room_key(c) for c in tr} & held
    # a seed is held out on its own floor only (one harvest run shares it across floors)
    seeds = {(c["seed"], c["stage"], c["stage_type"]) for c in cs}
    tr = generate_full(cat, 30, rng_seed=1, holdout=(held, seeds))
    assert not {(c["seed"], c["stage"], c["stage_type"]) for c in tr} & seeds


def test_alt_floor_challenge_stages_with_a_letter_and_waits_for_its_stage_type():
    suite = _suite(1)
    suite.challenges[0] |= {"stage": 3, "stage_type": 4}
    ctl = RoomEvalController(suite, None, agent=StubAgent())
    ctl.act(raw_obs(), 0)
    ctl.on_event(_ev("game_started", seed="RAND 0000", continued=False))
    ctl.on_event(_ev("game_started", seed="ABCD EFGH", continued=False))
    assert ctl.take_commands()[-1] == "stage 3c"
    ctl.on_event(_ev("new_level", stage=3, stage_type=0))              # wrong floor: wait
    assert ctl.state == "staging"
    ctl.on_event(_ev("new_level", stage=3, stage_type=4))
    assert ctl.state == "entering"


def test_results_name_their_suite_and_old_rows_are_recognized(tmp_path):
    from eval.suite_id import fingerprint, suite_of
    suite = _suite(1)
    suite.fingerprint = fingerprint(suite.challenges)
    ctl = RoomEvalController(suite, tmp_path, agent=StubAgent())
    _setup(ctl)
    ctl.on_event(_ev("game_end", gameover=True))
    row = json.loads((tmp_path / "results.jsonl").read_text().splitlines()[0])
    assert row["suite"] == "t" and row["suite_fp"] == suite.fingerprint
    assert suite_of([row]) == "t"
    old = {"challenge": "r001", "goto": "d.1027", "run_seed": "9ZQ1 KQVF"}   # rooms.toml r001
    assert suite_of([old]) == "rooms"
    assert suite_of([{"challenge": "r001", "goto": "d.1", "run_seed": "X"}]) == "unknown"
    assert suite_of([{"seed": "ABCD"}]) is None                             # a floor eval


def test_aggregate_refuses_to_compare_runs_from_different_suites(tmp_path):
    import pytest

    from eval.aggregate import main
    base = {"hits": {}, "hits_total": 0, "hits_per_room": 0, "rooms_entered": 1,
            "floors_cleared": 0, "stage_reached": 1, "counts": {}, "outcome": "success"}
    for name, suite in (("a", "rooms"), ("b", "rooms-wide")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "results.jsonl").write_text(json.dumps(
            base | {"seed": "r001", "challenge": "r001", "suite": suite}))
    with pytest.raises(SystemExit, match="different room suites"):
        main([str(tmp_path / "a"), "--vs", str(tmp_path / "b")])


def test_catalog_controller_harvests_alt_floors(tmp_path):
    ctl = CatalogController(Catalog(items=[{"id": 1}]), runs=1, path=tmp_path / "c.json",
                            floors=[(1, 0), (3, 4)])
    ctl.act(raw_obs(), 0)
    ctl.on_event(_ev("game_started", seed="AAAA BBBB", continued=False))
    assert ctl.take_commands() == ["restart 0", "stage 1"]
    ctl.on_event(_ev("new_level", stage=1, stage_type=0))
    ctl.on_event(_ev("catalog_rooms", seed="AAAA BBBB", stage=1, stage_type=0, curses=0,
                     rooms=[_room(7)]))
    assert ctl.take_commands()[-1] == "stage 3c"
    ctl.on_event(_ev("new_level", stage=3, stage_type=4))
    ctl.on_event(_ev("catalog_rooms", seed="AAAA BBBB", stage=3, stage_type=4, curses=0,
                     rooms=[_room(8)]))
    assert ctl.state == "done"
    cat = Catalog.load(tmp_path / "c.json")
    assert cat.floors() == [(1, 0), (3, 4)]
    assert [r.goto for r in cat.floor_rooms(3, 4, False)] == ["d.8"]


def test_catalog_stops_when_restart_keeps_a_seeded_runs_seed(tmp_path):
    ctl = CatalogController(Catalog(items=[{"id": 1}]), runs=3, path=tmp_path / "c.json",
                            floors=[(1, 0)])
    ctl.act(raw_obs(), 0)
    for _ in range(2):
        ctl.on_event(_ev("game_started", seed="SAME SEED", continued=False))
        ctl.on_event(_ev("new_level", stage=1, stage_type=0))
        ctl.on_event(_ev("catalog_rooms", seed="SAME SEED", stage=1, stage_type=0, curses=0,
                         rooms=[_room(7)]))
    assert ctl.state == "done" and ctl.done_runs == 1


def _boss_fight(npcs):
    suite = _suite()
    suite.challenges[0]["boss"] = True
    ctl = RoomEvalController(suite, None, agent=StubAgent())
    bridge = Bridge(mode="control", controller=ctl)
    _setup(ctl)
    ctl.take_commands()
    room = {"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}
    ctl.act(raw_obs(room=room, npcs=[npc(7, 2, hp=300, max_hp=600, boss=True)]), 1)
    ctl.act(raw_obs(room=room, npcs=npcs), 2)
    return ctl, bridge


def test_boss_dead_then_the_game_freezes_is_scored_a_win_and_restarted():
    # The Lamb (logged): the last obs has it at 0 of 600 HP, room not yet clear, then the
    # "victory lap?" prompt freezes the game; `restart` goes out while it's paused.
    ctl, bridge = _boss_fight([npc(7, 2, type=273, var=10, hp=0.0, max_hp=600, state=16)])
    bridge.on_stall(2.5)
    assert ctl.state == "running" and not bridge.pending
    bridge.on_stall(3.5)
    assert ctl.results[-1]["outcome"] == "success" and ctl.state == "restarting"
    assert [c["args"] for c in bridge.take_pending()] == [{"command": "restart 0"}]


def test_a_pause_with_the_boss_alive_is_not_a_win():
    ctl, bridge = _boss_fight([npc(7, 2, hp=50, max_hp=600, boss=True)])
    bridge.on_stall(60.0)
    assert ctl.state == "running" and not ctl.results and not bridge.pending
