import json
import queue
import socket
import threading

import numpy as np
import pytest

from bridge import schema as S
from bridge.logger import DemoLogger, load_session, read_raw
from bridge.server import Bridge, PatternController, ProtocolError, parse_user_line, run_session
from bridge.wire import LineConn
from tests.fixtures import raw_obs

HELLO = {"v": S.SCHEMA_VERSION, "t": "hello", "lua_version": "Lua 5.3"}


def test_hello_sets_mode_and_checks_schema():
    b = Bridge(mode="control")
    replies, _ = b.handle(HELLO)
    assert replies == [{"v": S.SCHEMA_VERSION, "t": "cmd", "name": "mode",
                        "args": {"mode": "control"}}]
    with pytest.raises(ProtocolError):
        b.handle({**HELLO, "v": S.SCHEMA_VERSION + 1})


def test_record_mode_logs_human_action(tmp_path):
    log = DemoLogger(tmp_path, session="s", chunk_steps=2)
    b = Bridge(mode="record", logger=log)
    b.handle(HELLO)
    b.handle({"v": S.SCHEMA_VERSION, "t": "event", "name": "game_started", "continued": False})
    replies, _ = b.handle(raw_obs(human=0b0100_0001))   # LEFT + SHOOTUP
    assert replies == []
    b.handle(raw_obs(human=0))
    b.handle(raw_obs(human=0b0000_0100))                # UP
    log.close()
    data = load_session(tmp_path / "s")
    assert data["act/move"].tolist() == [S.MOVE.index("W"), 0, S.MOVE.index("N")]
    assert data["act/shoot"].tolist() == [S.SHOOT.index("N"), 0, 0]
    assert data["meta/episode"].tolist() == [1, 1, 1]
    assert data["obs/tiles"].shape == (3, *S.OBS_SPEC["tiles"][0])
    # The second step's player features carry the first step's action as prev action.
    pm = S.PLAYER_FEATURES.index("prev_move_W")
    assert data["obs/player"][1, pm] == 1
    kinds = [r["msg"]["t"] for r in read_raw(tmp_path / "s")]
    assert kinds.count("obs") == 3 and "hello" in kinds


def test_control_mode_replies_with_act_for_that_frame():
    b = Bridge(mode="control", controller=PatternController("square"))
    replies, _ = b.handle(raw_obs(mode="control", frame=42, step=0))
    assert [r["t"] for r in replies] == ["act"]
    assert replies[0]["frame"] == 42 and replies[0]["move"] == S.MOVE.index("N")


def test_user_commands_go_out_before_the_act():
    b = Bridge(mode="control")
    parse_user_line(b, "giveitem c118")
    replies, _ = b.handle(raw_obs(mode="control"))
    assert [r["t"] for r in replies] == ["cmd", "act"]


def test_typos_are_not_sent_to_the_game():
    b = Bridge()
    parse_user_line(b, "pattern spattern square")
    parse_user_line(b, "mode contrl")
    assert b.pending == []


@pytest.mark.parametrize("pattern", ["still", "square", "spin", "random"])
def test_patterns_stay_in_range(pattern):
    c = PatternController(pattern)
    for step in range(200):
        m, s = c.act({}, step)
        assert 0 <= m < S.N_MOVE and 0 <= s < S.N_SHOOT


@pytest.mark.parametrize("bits,expected", [
    (0, ("none", "none")),
    (0b0000_0101, ("NW", "none")),
    (0b0000_1010, ("SE", "none")),
    (0b0000_0011, ("none", "none")),   # left+right cancel
    (0b1010_0000, ("none", "S")),      # down beats right
])
def test_input_bits_to_action(bits, expected):
    m, s = S.input_bits_to_action(bits)
    assert (S.MOVE[m], S.SHOOT[s]) == expected


def test_lineconn_handles_split_and_bad_lines():
    a, b = socket.socketpair()
    conn = LineConn(b, timeout=0.2)
    a.sendall(b'{"t":"obs","x":')
    assert conn.recv() is None
    a.sendall(b'1}\n{"t":"obs","x":nan}\n')
    assert conn.recv() == {"t": "obs", "x": 1}
    assert conn.recv()["t"] == "bad_json"
    a.close()
    assert conn.recv() is None and conn.closed


def test_lockstep_round_trip_over_tcp(tmp_path):
    """Fake mod: connect, hello, then 30 full lockstep obs -> act exchanges."""
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    result = {}

    def fake_mod():
        s = socket.create_connection(("127.0.0.1", port))
        f = s.makefile("rwb")

        def send(m):
            f.write(json.dumps(m).encode() + b"\n")
            f.flush()

        send(HELLO)
        mode_cmd = json.loads(f.readline())
        acts = []
        for step in range(30):
            msg = raw_obs(mode=mode_cmd["args"]["mode"], frame=2 * step, step=step)
            if step:
                del msg["room"]["grid"]          # the mod only resends the grid on change
            send(msg)
            acts.append(json.loads(f.readline()))
        result["acts"] = acts
        s.close()

    t = threading.Thread(target=fake_mod)
    t.start()
    sock, _ = listener.accept()
    log = DemoLogger(tmp_path, session="tcp")
    b = Bridge(mode="control", logger=log)
    run_session(LineConn(sock), b, queue.Queue())
    t.join(timeout=5)
    listener.close()
    log.close()

    acts = result["acts"]
    assert [a["frame"] for a in acts] == [2 * i for i in range(30)]
    assert [a["move"] for a in acts[:16]] == [1] * 15 + [3]
    data = load_session(tmp_path / "tcp")
    assert len(data["meta/frame"]) == 30 and data["meta/control"].all()
    assert np.all(data["obs/tiles"][:, 0, 0, 0] == 1)   # grid carried across steps


def test_hotkeys_toggle_mode_and_run_controller_commands():
    b = Bridge(mode="control", controller=PatternController("square"))
    b.handle({"v": S.SCHEMA_VERSION, "t": "hello"})
    replies, notes = b.handle({"v": S.SCHEMA_VERSION, "t": "event", "name": "hotkey", "key": "F5"})
    assert b.mode == "record"
    assert {"name": "mode", "args": {"mode": "record"}}.items() <= replies[0].items()
    shows = [r for r in replies if r.get("name") == "show"]
    assert shows and shows[0]["args"]["text"].startswith("[record]")
    b.handle({"v": S.SCHEMA_VERSION, "t": "event", "name": "hotkey", "key": "F7"})
    assert b.controller.pattern == "random"
    _, notes = b.handle({"v": S.SCHEMA_VERSION, "t": "event", "name": "hotkey", "key": "F9"})
    assert "not bound" in notes[0]


def test_eval_seed_guard_warns_on_suite_seeds():
    from bridge.server import eval_seeds
    seeds = eval_seeds()
    assert seeds.get("J7ZG 8CXZ") == "basement"     # from eval/suites/basement.toml
    b = Bridge(mode="record", guard_seeds=seeds)
    start = {"v": S.SCHEMA_VERSION, "t": "event", "name": "game_started", "continued": False}
    replies, notes = b.handle({**start, "seed": "J7ZG 8CXZ"})
    assert any("EVAL seed" in n for n in notes)
    shown = [r["args"]["text"] for r in replies if r.get("name") == "show"]
    assert shown and shown[-1].startswith("EVAL SEED J7ZG 8CXZ")
    # A fresh run on another seed clears it.
    _, notes = b.handle({**start, "seed": "ABCD EFGH"})
    assert not any("EVAL" in n for n in notes) and b.eval_seed_hit is None
