"""A trained policy as the live low level: the bridge -> agent -> PolicyCombat wiring."""

import argparse

import numpy as np
import pytest

from agent import policy_net as net
from agent.controller import AgentController
from agent.policy_combat import PolicyCombat, add_policy_args, combat_from_args
from agent.policy_numpy import NumpyPolicy, batch_of_one
from bridge import schema as S
from bridge.encode import Encoder
from bridge.server import Bridge, Controller
from eval.run_rooms import RoomEvalController, summarize
from tests.fixtures import npc, projectile, raw_obs
from tests.test_room_eval import ROOM_DEBUG_IDX, _setup, _suite


def _policy_file(tmp_path, seed=0, name="t-run"):
    """A random policy with noisy heads, so different observations get different actions."""
    arch = net.Arch()
    p = net.init_params(arch, seed)
    rng = np.random.default_rng(seed)
    for k in ("head/move/w", "head/shoot/w"):
        p[k] = rng.normal(0, 1.0, p[k].shape).astype(np.float32)
    path = tmp_path / name / "policy.npz"
    net.save(path, p, net.identity_stats(), arch, meta={"name": name})
    return path


class Recorder(Controller):
    def __init__(self):
        self.calls = []

    def on_encoded(self, obs):
        self.calls.append(("encoded", obs))

    def act(self, msg, step):
        self.calls.append(("act", msg))
        return S.MOVE.index("E"), S.SHOOT.index("N")

    def observe(self, msg):
        self.calls.append(("observe", msg))


def test_bridge_hands_the_encoded_obs_over_before_act_with_the_previous_action():
    rec = Recorder()
    b = Bridge(mode="control", controller=rec)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    b.handle(raw_obs(mode="control", npcs=[npc(10, 4)]))
    b.handle(raw_obs(mode="control", npcs=[npc(10, 4)]))
    kinds = [k for k, _ in rec.calls]
    assert kinds == ["encoded", "act", "encoded", "act"]
    first, second = rec.calls[0][1], rec.calls[2][1]
    pf = S.PLAYER_FEATURES
    assert first["player"][pf.index("prev_move_none")] == 1        # nothing sent yet
    assert second["player"][pf.index("prev_move_E")] == 1          # last step's act
    assert second["player"][pf.index("prev_shoot_N")] == 1
    b.handle(raw_obs(mode="record", human=1 << 1))                  # record mode too
    assert [k for k, _ in rec.calls[-2:]] == ["encoded", "observe"]


def test_policy_fights_through_the_bridge(tmp_path):
    path = _policy_file(tmp_path)
    agent = AgentController("fight", combat=PolicyCombat.load(path))
    assert agent.low_level == "t-run"
    b = Bridge(mode="control", controller=agent)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    pol = NumpyPolicy.load(path)
    enc, prev = Encoder(), (0, 0)
    scenes = [raw_obs(mode="control", npcs=[npc(10, 4)]),
              raw_obs(mode="control", npcs=[npc(3, 2), npc(12, 6)],
                      projectiles=[projectile(9, 4, -3.0, 0.0)]),
              raw_obs(mode="control", npcs=[npc(5, 6)])]
    for msg in scenes:
        replies, _ = b.handle(msg)
        act = replies[-1]
        obs, _ = enc.encode(msg, prev)                              # what training saw
        lm, ls = pol.logits(batch_of_one(obs))
        assert (act["move"], act["shoot"]) == (int(lm[0].argmax()), int(ls[0].argmax()))
        assert agent.mode == "combat" and agent.tier == "low"
        assert act["dbg"]["low"] == "t-run" and 0 < act["dbg"]["p"][0] <= 1
        prev = (act["move"], act["shoot"])
    assert "[t-run] fight/combat" in agent.status()


def test_policy_moves_but_never_shoots_while_waiting(tmp_path):
    agent = AgentController("fight", combat=PolicyCombat.load(_policy_file(tmp_path)))
    b = Bridge(mode="control", controller=agent)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    replies, _ = b.handle(raw_obs(mode="control", npcs=[]))        # room not clear, no targets
    assert agent.mode == "wait" and replies[-1]["shoot"] == 0


def test_policy_is_not_used_outside_combat(tmp_path):
    combat = PolicyCombat.load(_policy_file(tmp_path))
    agent = AgentController("walk", seed=1, combat=combat)
    b = Bridge(mode="control", controller=agent)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    for _ in range(3):
        b.handle(raw_obs(mode="control", room={"clear": True}))
    assert combat.steps == 0 and agent.mode != "combat"


def test_sampling_follows_the_probabilities(tmp_path):
    combat = PolicyCombat.load(_policy_file(tmp_path), sample=True, seed=0)
    obs, _ = Encoder().encode(raw_obs(npcs=[npc(10, 4)]), (0, 0))
    combat.observe(obs)
    moves = [combat.act(None)[0] for _ in range(300)]
    pm, _ = combat.policy.probs(obs)
    top = int(pm.argmax())
    assert len(set(moves)) > 1
    assert abs(moves.count(top) / 300 - pm[top]) < 0.1


def test_room_eval_passes_the_obs_on_and_labels_the_fighter(tmp_path):
    agent = AgentController("fight", combat=PolicyCombat.load(_policy_file(tmp_path)))
    ctl = RoomEvalController(_suite(1), None, agent=agent)
    b = Bridge(mode="control", controller=ctl)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    _setup(ctl)
    b.handle(raw_obs(mode="control", npcs=[npc(10, 4)],
                     room={"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}))
    assert ctl.state == "running" and agent.room.combat.steps == 1
    b.handle(raw_obs(mode="control", room={"idx": ROOM_DEBUG_IDX, "variant": 123,
                                           "clear": True}))
    r = ctl.results[-1]
    assert r["outcome"] == "success" and r["low_level"] == "t-run"
    assert "fighter (low level, when the bot plays): t-run" in summarize(
        ctl.results, ctl.suite, "bot", rev="x", low_level=ctl.low_level)


def test_policy_cli_args(tmp_path):
    path = _policy_file(tmp_path)
    ap = argparse.ArgumentParser()
    add_policy_args(ap)
    assert combat_from_args(ap.parse_args([])) is None
    assert combat_from_args(ap.parse_args(["--policy", str(path.parent)])).name == "t-run"
    assert combat_from_args(ap.parse_args(["--policy", str(path), "--sample"])).sample
    with pytest.raises(SystemExit):
        combat_from_args(ap.parse_args(["--policy", str(tmp_path / "nope")]))
    with pytest.raises(SystemExit):
        combat_from_args(ap.parse_args(["--sample"]))


def _no_grid(**kw):
    msg = raw_obs(**kw)
    del msg["room"]["grid"]                 # the mod sends the grid only when it changes
    return msg


def test_takeover_mid_room_the_bot_plays_on_f5(tmp_path):
    """Human mode: you enter the room (the grid arrives while recording), then F5 hands
    control to the bot. It must have watched, or it never learns the grid and idles."""
    agent = AgentController("fight", combat=PolicyCombat.load(_policy_file(tmp_path)))
    ctl = RoomEvalController(_suite(1), None, player="human", agent=agent)
    b = Bridge(mode="record", controller=ctl)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    _setup(ctl, control=False)
    room = {"idx": ROOM_DEBUG_IDX, "variant": 123, "clear": False}
    b.handle(raw_obs(mode="record", npcs=[npc(10, 4)], room=room))    # grid sent here
    b.handle(_no_grid(mode="record", npcs=[npc(10, 4)], room=room))
    assert ctl.state == "running"
    replies, _ = b.handle(_no_grid(mode="control", npcs=[npc(10, 4)], room=room))   # F5
    assert agent.mode == "combat" and agent.room.combat.steps == 1
    assert replies[-1]["dbg"]["mode"] == "combat"


def test_agent_run_f5_mid_room_the_bot_plays():
    agent = AgentController("fight")
    b = Bridge(mode="record", controller=agent)
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    b.handle(raw_obs(mode="record", npcs=[npc(10, 4)]))
    b.handle(_no_grid(mode="control", npcs=[npc(10, 4)]))
    assert agent.mode == "combat"


def test_beam_reflex_is_opt_in_and_named(tmp_path):
    path = _policy_file(tmp_path)
    p = argparse.ArgumentParser()
    add_policy_args(p)
    plain = combat_from_args(p.parse_args(["--policy", str(path)]))
    beams = combat_from_args(p.parse_args(["--policy", str(path), "--beams"]))
    assert plain.beams is None and plain.name == "t-run"
    assert beams.beams is not None and beams.name == "t-run-beams"
    with pytest.raises(SystemExit):
        combat_from_args(p.parse_args(["--beams"]))
