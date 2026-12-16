"""Tests for the M0 spike bridge: protocol logic plus a real-socket lockstep
round trip against a fake mod that speaks the same JSONL as mod/main.lua."""

import json
import socket
import threading

import pytest

from bridge import spike_server as srv
from bridge.schema import MOVE, SCHEMA_VERSION, SHOOT, input_bits_to_action


def obs(step, mode="control", **extra):
    msg = {"v": SCHEMA_VERSION, "t": "obs", "frame": 2 * step, "step": step,
           "mode": mode, "timeout": False, "wait_ms": 0.5, "human_ci": 0}
    msg.update(extra)
    return msg


def test_hello_sets_mode_and_checks_schema():
    logic = srv.SpikeLogic(mode="control")
    replies, _ = logic.handle({"v": SCHEMA_VERSION, "t": "hello"})
    assert replies == [{"v": SCHEMA_VERSION, "t": "cmd", "name": "mode",
                        "args": {"mode": "control"}}]
    with pytest.raises(srv.ProtocolError):
        logic.handle({"v": SCHEMA_VERSION + 1, "t": "hello"})


def test_control_obs_gets_exactly_one_act():
    logic = srv.SpikeLogic(pattern="square")
    replies, _ = logic.handle(obs(0))
    assert [r["t"] for r in replies] == ["act"]
    act = replies[0]
    assert 0 <= act["move"] < len(MOVE) and 0 <= act["shoot"] < len(SHOOT)
    assert act["use_active"] == 0


def test_record_obs_gets_no_act():
    logic = srv.SpikeLogic()
    replies, _ = logic.handle(obs(0, mode="record", human_ci=0b0100_0001))
    assert replies == []
    assert logic.stats.human == {"W/N": 1}


def test_user_commands_go_out_before_the_act():
    logic = srv.SpikeLogic()
    srv.parse_user_line(logic, "giveitem c118")
    replies, _ = logic.handle(obs(3))
    assert [r["t"] for r in replies] == ["cmd", "act"]
    assert replies[0]["args"] == {"command": "giveitem c118"}


def test_typo_in_mode_or_pattern_is_not_sent_to_the_game():
    logic = srv.SpikeLogic()
    srv.parse_user_line(logic, "pattern spattern square")
    srv.parse_user_line(logic, "mode contrl")
    assert logic.pending == []


@pytest.mark.parametrize("pattern", srv.PATTERNS)
def test_patterns_stay_in_range(pattern):
    logic = srv.SpikeLogic(pattern=pattern)
    for step in range(200):
        move, shoot = logic.action(step)
        assert 0 <= move < len(MOVE) and 0 <= shoot < len(SHOOT)


@pytest.mark.parametrize("bits,expected", [
    (0, ("none", "none")),
    (0b0000_0001, ("W", "none")),
    (0b0000_0101, ("NW", "none")),
    (0b0000_1010, ("SE", "none")),
    (0b0000_0011, ("none", "none")),   # left+right cancel
    (0b0001_0000, ("none", "W")),
    (0b1010_0000, ("none", "S")),      # down beats right
])
def test_input_bits_to_action(bits, expected):
    move, shoot = input_bits_to_action(bits)
    assert (MOVE[move], SHOOT[shoot]) == expected


def test_lineconn_handles_split_and_bad_lines():
    a, b = socket.socketpair()
    conn = srv.LineConn(b, timeout=0.2)
    a.sendall(b'{"t":"obs","x":')
    assert conn.recv() is None                       # partial line: keep waiting
    a.sendall(b'1}\n{"t":"obs","x":nan}\n')
    assert conn.recv() == {"t": "obs", "x": 1}
    assert conn.recv()["t"] == "bad_json"
    a.close()
    assert conn.recv() is None and conn.closed


def test_lockstep_round_trip_over_tcp(tmp_path):
    """Fake mod: connect, hello, then 50 lockstep obs -> act exchanges."""
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    result = {}

    def fake_mod():
        s = socket.create_connection(("127.0.0.1", port))
        f = s.makefile("rwb")

        def send(m):
            f.write(json.dumps(m).encode() + b"\n")
            f.flush()

        def recv():
            return json.loads(f.readline())

        send({"v": SCHEMA_VERSION, "t": "hello", "lua_version": "Lua 5.3"})
        mode_cmd = recv()
        acts = []
        for step in range(50):
            send(obs(step, mode=mode_cmd["args"]["mode"]))
            acts.append(recv())
        result["mode_cmd"], result["acts"] = mode_cmd, acts
        s.close()

    t = threading.Thread(target=fake_mod)
    t.start()
    sock, _ = listener.accept()
    conn = srv.LineConn(sock)
    logic = srv.SpikeLogic(mode="control", pattern="square")
    with open(tmp_path / "log.jsonl", "w") as log:
        srv._session(conn, logic, log, srv.queue.Queue())
    t.join(timeout=5)
    listener.close()

    assert result["mode_cmd"]["args"]["mode"] == "control"
    acts = result["acts"]
    assert len(acts) == 50 and all(a["t"] == "act" for a in acts)
    assert [a["move"] for a in acts[:16]] == [1] * 15 + [3]   # N for 15 steps, then E
    assert (tmp_path / "log.jsonl").read_text().count('"dir": "in"') == 51
