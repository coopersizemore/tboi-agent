"""The eval queue (eval/evalq.py), verdicts and protocols, with a fake eval process."""

import copy
import json
import os
import socket
import sys
import time
import tomllib

import pytest

from bridge import games
from eval import evalq as Q
from eval import power
from eval import verdict as V
from eval.budget import BY_KEY

# Plays one unit per line of plan.txt from where it is, as the real evals do on stdout/stdin.
FAKE = """
import json, os, sys, threading, time, queue
out, start, count, pace = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
lines = queue.Queue()
threading.Thread(target=lambda: [lines.put(x.strip()) for x in sys.stdin], daemon=True).start()
os.makedirs(out)
print("results -> " + out, flush=True)
stop = False
plan = json.load(open(sys.argv[5]))
for i in range(start, start + count):
    if stop: break
    print("=== seed", i, flush=True)
    t = time.time()
    while time.time() - t < pace:
        try: said = lines.get(timeout=0.01)
        except queue.Empty: continue
        if said == "quit": sys.exit(0)
        if said == "finish": stop = True
    with open(out + "/results.jsonl", "a") as f: f.write(json.dumps(plan[i]) + "\\n")
    print("--- done", i, flush=True)
print("eval finished: type `quit`", flush=True)
while lines.get() != "quit": pass
"""

CONF = {
    "protocol": {
        "smoke": {"id": "smoke", "title": "Room check", "unit": "rooms", "units": 12,
                  "minutes": 12, "runner": "rooms", "suite": "s", "measure": "rooms"},
        "duel": {"id": "duel", "title": "Duel", "unit": "gauntlets", "units": 2, "minutes": 2,
                 "runner": "rooms", "suite": "s", "measure": "gauntlet", "play_baseline": True},
        "endless": {"id": "endless", "title": "Endless", "unit": "runs", "units": 30,
                    "minutes": 30, "runner": "floors", "suite": "s", "measure": "budget",
                    "looks": [[10, 0.01], [20, 0.02], [30, 0.045]], "futile_at": 20}},
    "plan": {"candidate": {"id": "candidate", "title": "Full", "steps": ["smoke", "endless"]}},
    "fighter": {"old": {"id": "old", "policy": "runs/old/best.npz",
                        "results": {"smoke": ["base/smoke"], "endless": ["base/endless"]}}},
}


def _room(i, hits=2, outcome="success"):
    return {"seed": f"r{i:03d}", "challenge": f"r{i:03d}", "goto": f"d.{i}", "run_seed": "S",
            "suite": "s", "boss": False, "outcome": outcome, "hits_total": hits,
            "hits_per_room": hits}


def _floor(i, stage):
    return {"seed": f"SEED {i:04d}", "outcome": "death", "stage_reached": stage}


def _dump(path, rows):
    path.mkdir(parents=True)
    (path / "results.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")


class Fake(Q.Runner):
    """Runs FAKE instead of an eval. `plan`: the rows it will produce."""

    def __init__(self, store, plan, pace=0.03, **kw):
        super().__init__(store, busy=kw.pop("busy", lambda: False), poll=0.005, **kw)
        self._fits = {"abc1234": True}
        self.plan, self.pace, self.played = plan, pace, []

    def code(self, commit):
        return self.store.root

    def argv(self, job, code):
        root = self.store.root
        (root / "fake.py").write_text(FAKE)
        (root / "plan.json").write_text(json.dumps(self.plan))
        n = len(list(root.glob("eval/results/*")))
        self.played.append(job["id"])
        return [sys.executable, "-u", str(root / "fake.py"), str(root / f"eval/results/{n}"),
                str(job["done"]), str(self.target(job) - job["done"]), str(self.pace),
                str(root / "plan.json")]


@pytest.fixture
def store(tmp_path, monkeypatch):
    for run in ("old", "new"):
        (tmp_path / "runs" / run).mkdir(parents=True)
        (tmp_path / "runs" / run / "best.npz").write_bytes(run.encode())
    _dump(tmp_path / "base" / "smoke", [_room(i) for i in range(12)])
    _dump(tmp_path / "base" / "endless", [_floor(i, 3) for i in range(30)])
    monkeypatch.setattr(Q, "git", lambda *a, **kw: "abc1234")
    # The logs behind the results don't exist here: judge full runs by the stage alone.
    monkeypatch.setitem(V.JUDGES, "budget", V.look)
    return Q.Store(tmp_path / "q", tmp_path, CONF)


def _run(runner, turns=1):
    for _ in range(turns):
        runner.turn()


# ---------------------------------------------------------------- playing

def test_a_job_plays_and_gets_its_verdict(store):
    [job] = store.add("smoke", "runs/new")
    assert job["policy"] == "runs/new/best.npz" and job["against"] == ["old"]
    r = Fake(store, [_room(i, hits=0) for i in range(12)])
    _run(r)
    done = store.job(job["id"])
    assert (done["status"], done["done"]) == ("done", 12)
    v = store.verdicts(job["id"])["old"]
    assert v["call"] == "better" and v["main"]["diff"] == -2
    assert "Clearly better" in (store.home / "verdicts" / f"{job['id']}.md").read_text()
    assert not r.turn()                                    # nothing left
    assert "against old" in Q.text_overview(store)


def test_giving_the_game_back_keeps_what_was_played(store):
    [job] = store.add("smoke", "runs/new")
    r = Fake(store, [_room(i) for i in range(12)], pace=0.1)
    first = {}

    def busy():                                            # asked as the job starts
        if not first:
            first["t"] = 1
            import threading
            threading.Timer(0.6, store.give).start()
        return False
    r.busy = busy
    _run(r)
    half = store.job(job["id"])
    assert half["status"] == "queued" and 0 < half["done"] < 12
    assert not r.turn() and store.runner()["state"] == "paused"
    store.resume()
    r.pace = 0.01
    _run(r)
    done = store.job(job["id"])
    assert done["status"] == "done" and len(done["results"]) == 2
    assert [x["seed"] for x in Q.rows_of(done, store.root)] == [f"r{i:03d}" for i in range(12)]


def test_now_means_now(store):
    store.add("smoke", "runs/new")
    r = Fake(store, [_room(i) for i in range(12)], pace=30)
    import threading
    threading.Timer(0.5, store.give, [True]).start()
    t = time.time()
    _run(r)
    assert time.time() - t < 10 and store.jobs()[0]["status"] == "queued"
    assert store.jobs()[0].get("tries", 0) == 0            # not a failure
    assert store.jobs()[0]["results"] == []                # an empty folder can't be resumed


def test_full_runs_stop_early_when_settled(store):
    [job] = store.add("endless", "runs/new")
    _run(Fake(store, [_floor(i, 5) for i in range(30)], pace=0.1))
    done = store.job(job["id"])
    assert done["status"] == "done" and 10 <= done["done"] < 20
    assert done["early"] == "clearly better after 10 runs"
    assert store.verdicts(job["id"])["old"]["call"] == "better"


def test_full_runs_stop_when_they_can_only_tie(store):
    [job] = store.add("endless", "runs/new")
    _run(Fake(store, [_floor(i, 3 + (i % 2) - (i % 2 == 0)) for i in range(30)], pace=0.1))
    done = store.job(job["id"])
    assert 20 <= done["done"] < 30 and "not ahead after 20" in done["early"]
    assert store.verdicts(job["id"])["old"]["call"] == "unclear"


def test_a_plan_ends_where_the_policy_comes_out_worse(store):
    smoke, endless = store.add("candidate", "runs/new")
    assert endless["after"] == smoke["id"]
    r = Fake(store, [_room(i, hits=5) for i in range(12)])
    _run(r, 2)
    assert store.verdicts(smoke["id"])["old"]["call"] == "worse"
    last = store.job(endless["id"])
    assert last["status"] == "skipped" and "worse than old" in last["reason"]
    assert r.played == [smoke["id"]]


def test_a_job_that_never_gets_anywhere_fails_and_the_next_one_plays(store):
    [bad] = store.add("smoke", "runs/new")
    [good] = store.add("smoke", "runs/new")
    r = Fake(store, [_room(i) for i in range(12)])
    real = r.argv
    r.argv = lambda job, code: ([sys.executable, "-c", "print('no such suite')"]
                                if job["id"] == bad["id"] else real(job, code))
    _run(r, Q.TRIES + 1)
    assert store.job(bad["id"])["status"] == "failed"
    assert "no such suite" in store.job(bad["id"])["reason"]
    assert store.job(good["id"])["status"] == "done"


def test_a_changed_policy_is_not_played(store):
    [job] = store.add("smoke", "runs/new")
    (store.root / "runs/new/best.npz").write_bytes(b"trained on")
    _run(Fake(store, []))
    assert store.job(job["id"])["status"] == "failed"


def test_the_runner_waits_for_the_game_and_presses_space_when_it_stalls(store, monkeypatch):
    store.add("smoke", "runs/new")
    r = Fake(store, [], busy=lambda: True)
    assert not r.turn() and r.played == [] and store.runner()["state"] == "busy"
    monkeypatch.setattr(Q, "STALL_S", 0.2)
    monkeypatch.setattr(Q, "PRESS_EVERY_S", 0.1)
    pressed, needed = [], []
    r = Fake(store, [_room(i) for i in range(12)], pace=1.2)
    r.press = lambda: pressed.append(1) or "pressed space"
    beat = r.beat
    r.beat = lambda *a, **kw: needed.append(r.needs_you) or beat(*a, **kw)
    import threading
    threading.Timer(1.0, store.give, [True]).start()
    _run(r)
    assert len(pressed) == Q.PRESSES                       # then it leaves the keyboard alone
    assert any("didn't help" in n for n in needed) and r.needs_you == ""


def _impatient(monkeypatch):
    for name, value in (("CONNECT_S", 0.1), ("STALL_S", 0.2), ("PRESS_EVERY_S", 0.05)):
        monkeypatch.setattr(Q, name, value)


def _mute(store, pressed, had_a_run, seconds=1.5):
    """A runner whose eval never hears from the game."""
    r = Fake(store, [], press=lambda: pressed.append(1) or "pressed space",
             had_a_run=had_a_run)
    r.argv = lambda job, code: [sys.executable, "-c", f"import time; time.sleep({seconds})"]
    return r


def test_a_game_never_heard_from_is_pressed_if_it_was_in_a_run(store, monkeypatch):
    """12-24: the game died while the runner was restarting and never called in again."""
    _impatient(monkeypatch)
    for in_a_run, presses in ((True, Q.PRESSES), (False, 0)):
        [job] = store.add("smoke", "runs/new")
        pressed, needed = [], []
        r = _mute(store, pressed, lambda was=in_a_run: was)
        beat = r.beat
        r.beat = lambda *a, r=r, beat=beat, needed=needed, **kw: (needed.append(r.needs_you)
                                                             or beat(*a, **kw))
        _run(r)
        assert len(pressed) == presses
        assert any("didn't help" in n for n in needed) == in_a_run
        assert any("isn't connected" in n for n in needed)
        store.remove(job["id"])


def test_a_game_taken_back_is_never_pressed(store, monkeypatch):
    _impatient(monkeypatch)
    store.add("smoke", "runs/new")
    pressed = []
    r = _mute(store, pressed, lambda: True)
    r.busy = lambda: store.give() or False             # taken back as the job starts
    _run(r)
    assert not pressed
    assert not r.turn() and not pressed


def test_a_second_game_not_in_a_run_is_pressed_only_if_it_was(store, monkeypatch):
    monkeypatch.setattr(Q, "STALL_S", 0.0)
    monkeypatch.setattr(Q, "PRESS_EVERY_S", 0.0)
    store.add("smoke", "runs/new")
    for was, presses in ((False, 0), (True, Q.PRESSES)):
        pressed = []
        _, b = _two(store, [], in_a_run=lambda: False, had_a_run=lambda was=was: was,
                    press=lambda pressed=pressed: pressed.append(1) or "pressed space")
        for _ in range(Q.PRESSES + 3):
            assert not b.turn()
            time.sleep(0.02)
        assert len(pressed) == presses
    assert "didn't help" in store.runner(2)["needs_you"]
    store.give(game=2)
    _, b = _two(store, [], in_a_run=lambda: False, had_a_run=lambda: True,
                press=lambda: pytest.fail("the user has the game"))
    assert not b.turn()


def _games(tmp_path, notes=()):
    home = tmp_path / "games"
    home.mkdir(exist_ok=True)
    for old in home.glob("*.json"):
        old.unlink()
    for game, pid in notes:
        (home / f"{game}.json").write_text(f'{{"pid": {pid}, "port": {games.PORTS[game]}}}')
    return home


def _proc(*ports, age=60.0):
    return {"start": time.time() - age, "ports": list(ports)}


def test_which_window_is_a_game(tmp_path):
    def find(game, procs, *notes):
        return games.find_process(game, procs, _games(tmp_path, notes))[0]

    # A live connection says which is which.
    assert find(2, {10: _proc(8125), 11: _proc(8123)}) == 10
    # No connection: the launcher's note.
    assert find(2, {10: _proc(), 11: _proc(8123)}, (2, 10)) == 10
    # Its process is gone: no other window will do.
    assert find(2, {11: _proc()}, (2, 10)) is None
    assert find(2, {11: _proc()}) is None
    # A note whose process id now belongs to a copy started another time.
    assert find(2, {10: _proc(age=4000.0)}, (2, 10)) is None
    # Connected as another game: not this one, whatever the note says.
    assert find(2, {10: _proc(8126)}, (2, 10)) is None
    # Game 1 without a note: the one copy that is no other game's.
    assert find(1, {10: _proc(), 11: _proc(8125), 12: _proc()}, (3, 12)) == 10
    assert find(1, {11: _proc(8125)}) is None
    pid, why = games.find_process(1, {10: _proc(), 11: _proc()}, _games(tmp_path))
    assert pid is None and "couldn't tell" in why
    # A connection to something else (Steam) tells nothing.
    assert find(1, {10: _proc(27060)}) == 10


def test_a_run_is_shown_by_a_log_since_the_game_started(tmp_path):
    home = _games(tmp_path)

    def log(name, size=5000, age=0.0, kind="eval"):
        d = tmp_path / "data" / kind / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "raw.jsonl.gz").write_bytes(b"x" * size)
        os.utime(d / "raw.jsonl.gz", (time.time() - age,) * 2)

    def was(game=2, age=600.0):
        procs = {10: _proc(age=age)}
        if game != 1:
            _games(tmp_path, [(game, 10)])
            os.utime(home / f"{game}.json", (procs[10]["start"],) * 2)
        return Q.was_in_a_run(game, tmp_path, procs, home)

    assert not was()                                    # never heard: maybe at its menus
    log("20261224-134900-p8125", size=40)               # the new eval's log, still empty
    log("20261224-120000")                              # another game's
    assert not was()
    log("20261224-130000-p8125", age=300.0)
    assert was()
    assert not was(age=100.0)                           # from before this process
    log("20261224-130000-p8125", age=Q.RECENT_S + 60)
    assert not was(age=10000.0)                         # too long ago
    assert Q.last_heard(8123, tmp_path) > Q.last_heard(8125, tmp_path)
    # Since 12-25 the names go on after the stamp: nothing was found, so nothing was pressed.
    log("20261231-163605-p8126-ppo-v29-600m-endless", age=200.0)
    assert was(game=3) and not was(game=2, age=10000.0)
    log("20261231-163700-ppo-v29-600m-endless", age=100.0)
    assert Q.last_heard(8123, tmp_path) > Q.last_heard(8126, tmp_path) > 0


def test_recover_requeues_what_a_dead_runner_left(store):
    [job] = store.add("smoke", "runs/new")
    store.save_state({**store.job(job["id"]), "status": "running", "pid": 0})
    Fake(store, []).recover()
    assert store.job(job["id"])["status"] == "queued"


# ---------------------------------------------------------------- several games

def _two(store, plan, pace=0.05, **second):
    a = Fake(store, plan, pace)
    b = Fake(store, plan, pace, game=2, **{"is_open": lambda: True, "in_a_run": lambda: True,
                                           **second})
    a.peers, b.peers = [b], [a]
    return a, b


def test_a_second_game_takes_the_next_job(store):
    import threading
    first, second = (store.add("smoke", "runs/new")[0]["id"] for _ in range(2))
    a, b = _two(store, [_room(i, hits=0) for i in range(12)])
    b.argv = lambda job, code, real=b.argv: [
        str(store.root / "eval/results/two") if i == 3 else x
        for i, x in enumerate(real(job, code))]
    ta = threading.Thread(target=a.turn)
    ta.start()
    while store.job(first)["status"] == "queued":
        time.sleep(0.005)
    assert b.turn()
    ta.join()
    jobs = [store.job(first), store.job(second)]
    assert (a.played, b.played) == ([first], [second])
    assert [j["status"] for j in jobs] == ["done", "done"] and [j["done"] for j in jobs] == [12, 12]
    assert [j["game"] for j in jobs] == [1, 2] and all(j["beside"] for j in jobs)
    assert "another game was open" in (store.home / "verdicts" / f"{second}.md").read_text()


def test_two_games_never_play_the_same_job(store):
    import threading
    ids = [store.add("smoke", "runs/new")[0]["id"] for _ in range(6)]
    a, b = _two(store, [])
    for r in (a, b):                                  # both have seen the job before claiming it
        r.play = lambda job, r=r: (r.played.append(job["id"]),
                                   store.save_state({**job, "status": "done"}))
        r.busy = lambda: time.sleep(0.01) or False

    def go(r):
        while r.turn():
            pass
    ts = [threading.Thread(target=go, args=(r,)) for r in (a, b)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(a.played + b.played) == sorted(ids)


def test_the_second_game_only_plays_when_it_can(store):
    [job] = store.add("smoke", "runs/new")
    for kw, state in (({"is_open": lambda: False}, "closed"),
                      ({"in_a_run": lambda: False}, "waiting")):
        _, b = _two(store, [], **kw)
        assert not b.turn() and store.runner(2)["state"] == state
        assert store.job(job["id"])["status"] == "queued"        # game 1 can still have it
    assert "save slot 3" in store.runner(2)["needs_you"]
    assert "save slot 3" in Q.text_overview(store) or not store.runner()["alive"]
    _, b = _two(store, [])
    b._fits = {"abc1234": False}
    assert not b.turn() and "game 1" in store.runner(2)["blocked"][job["id"]]


def test_one_game_can_be_given_back(store):
    store.give(game=2)
    assert not store.settings(1)["paused"] and store.settings(2)["paused"]
    store.add("smoke", "runs/new")
    _, b = _two(store, [])
    assert not b.turn() and store.runner(2)["state"] == "paused"
    store.give()                                                 # all of them
    assert store.settings(1)["paused"] and store.settings() == {"paused": True,
                                                                "give": "after_run"}
    store.resume(game=1)
    assert not store.settings(1)["paused"] and store.settings(2)["paused"]
    store.resume(game=2)
    assert not store.settings(2)["paused"] and store.settings(3)["paused"]
    _, c = _two(store, [], is_open=lambda: False)
    assert not c.turn() and store.runner(2)["state"] == "closed"   # rather than "paused"
    store.resume()
    assert store.settings() == {"paused": False, "give": ""}


def test_four_games_play_four_jobs_at_once(store):
    import threading

    from bridge import games
    ids = [store.add("smoke", "runs/new")[0]["id"] for _ in range(4)]
    together = threading.Barrier(4, timeout=20)
    players = [Fake(store, [], game=n, is_open=lambda: True, in_a_run=lambda: True)
               for n in games.PORTS]
    for r in players:
        r.play = lambda job, r=r: (together.wait(), r.played.append(job["id"]))
    ts = [threading.Thread(target=r.turn) for r in players]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(sum((r.played for r in players), [])) == sorted(ids)
    assert len({r.port for r in players}) == 4


def test_closed_games_past_the_second_are_not_listed(store):
    Q.write_json(store.home / "runner.json", {"time": time.time(), "state": "idle"})
    for n, state in ((2, "closed"), (3, "closed"), (4, "idle")):
        Q.write_json(Q.runner_file(store.home, n), {"time": time.time(), "state": state})
    text = Q.text_overview(store)
    assert "game 2: closed" in text and "game 3" not in text and "game 4: idle" in text


def test_a_verdict_waits_for_a_baseline_played_at_the_same_time(store):
    base, mine = store.add("duel", "runs/new")
    [after] = store.add("smoke", "runs/new")
    store.edit(after["id"], after=mine["id"])
    _dump(store.root / "eval/results/mine", [_room(i, hits=0) for i in range(12)])
    _dump(store.root / "eval/results/base", [_room(i) for i in range(12)])
    r = Fake(store, [])
    r.protocol = lambda job, real=r.protocol: {**real(job), "measure": "rooms"}
    store.save_state({**store.job(mine["id"]), "status": "done",
                      "results": ["eval/results/mine"]})
    r.judge(store.job(mine["id"]), r.protocol(mine))
    assert store.verdicts(mine["id"]) == {}
    with pytest.raises(Q.Blocked, match="needs " + base["id"]):
        r.ready(store.job(after["id"]))
    done = {**store.job(base["id"]), "status": "done", "results": ["eval/results/base"]}
    store.save_state(done)
    r.judge_waiting(done)
    assert store.verdicts(mine["id"])["old"]["call"] == "better"
    assert r.ready(store.job(after["id"]))


def test_a_job_that_cannot_start_is_not_left_running(store):
    [job] = store.add("smoke", "runs/new")
    r = Fake(store, [])
    r.code = lambda commit: (_ for _ in ()).throw(OSError("disk full"))
    _run(r)
    assert store.job(job["id"])["status"] == "queued"
    _run(r, Q.TRIES - 1)
    assert "disk full" in store.job(job["id"])["reason"]


def test_games_have_their_own_port_and_are_found_when_in_a_run():
    import threading

    from bridge import games
    assert games.game_port("1") == Q.DEFAULT_PORT and games.game_port("2") == 8125
    assert Q.LOCK_PORT not in games.PORTS.values() and 1 not in games.SLOTS.values()
    with pytest.raises(Exception, match="choose from"):
        games.game_port("5")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert not games.in_a_run(port, wait=0.05)

    def mod():
        for _ in range(100):
            try:
                return socket.create_connection(("127.0.0.1", port), 0.2).close()
            except OSError:
                time.sleep(0.02)
    t = threading.Thread(target=mod)
    t.start()
    assert games.in_a_run(port, wait=5)
    t.join()


@pytest.mark.skipif(sys.platform != "win32", reason="Winsock errors")
def test_the_mod_notices_when_the_look_for_a_run_hangs_up():
    """12-31: on a death screen the mod believed for hours that it was still connected (C50)."""
    import threading

    def receive_0(c):
        """LuaSocket 3.0's socket_recv on Windows (src/wsocket.c) with a timeout of 0."""
        try:
            return "data" if c.recv(8192) else "closed"
        except BlockingIOError:
            return "timeout"
        except OSError as e:
            return "timeout" if e.winerror == 10054 else "closed"     # WSAECONNRESET

    def after(close):
        with socket.create_server(("127.0.0.1", 0)) as s, \
                socket.create_connection(s.getsockname()) as c:
            conn = s.accept()[0]
            c.sendall(b'{"t": "hello"}\n')
            time.sleep(0.05)                                  # it has arrived
            c.setblocking(False)
            t = threading.Thread(target=close, args=(conn,))
            t.start()
            end, said = time.time() + 0.5, "timeout"
            while said == "timeout" and time.time() < end:    # a render frame each
                time.sleep(0.016)
                said = receive_0(c)
        t.join()
        return said

    assert after(socket.socket.close) == "timeout"            # why hang_up is there
    assert after(games.hang_up) == "closed"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows processes")
def test_an_open_copy_is_known_by_its_process(tmp_path, monkeypatch):
    import os
    from pathlib import Path

    from bridge import games
    assert not games.is_open(2, tmp_path)
    (tmp_path / "2.json").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    assert not games.is_open(2, tmp_path)                        # some other program now
    monkeypatch.setattr(games, "EXE", games.process_exe(os.getpid()))
    assert Path(games.EXE).suffix == ".exe" and games.is_open(2, tmp_path)


# ---------------------------------------------------------------- the queue itself

def test_order_hold_and_remove(store):
    a, b, c = (store.add("smoke", "runs/new")[0]["id"] for _ in range(3))
    store.move(c, -1)
    assert [j["id"] for j in store.jobs()] == [a, c, b]
    store.move(a, -1)                                      # already first
    store.edit(a, hold=True)
    r = Fake(store, [_room(i) for i in range(12)], pace=0)
    _run(r)
    assert r.played == [c]
    store.remove(b)
    assert [j["id"] for j in store.jobs()] == [a, c]
    with pytest.raises(ValueError):
        store.move(c, 1)                                   # done


def test_add_refuses_nonsense(store):
    for args in (("smoke", "runs/none"), ("nothing", "runs/new"),
                 ("smoke", "runs/new", ["wings"]), ("smoke", "runs/new", [], ["nobody"])):
        with pytest.raises(ValueError):
            store.add(*args)
    assert store.jobs() == []


def test_the_policy_to_beat_plays_first_once(store):
    first, mine = store.add("duel", "runs/new")
    assert (first["policy"], first["against"]) == ("runs/old/best.npz", [])
    assert len(store.add("duel", "runs/new", ["beams"])) == 1       # it's queued already
    assert mine["policy"] == "runs/new/best.npz"


def test_a_short_try_out_is_not_a_baseline(store):
    [short] = store.add("duel", "runs/old", units=1)
    store.save_state({**store.job(short["id"]), "status": "done", "results": ["base/smoke"]})
    assert store.results("old", "duel") == []
    assert len(store.add("duel", "runs/new")) == 2


def test_a_replay_waits_for_its_seeds(store):
    for f in (store.root / "base" / "endless").iterdir():
        f.unlink()
    [job] = store.add("endless", "runs/new")
    r = Fake(store, [])
    assert not r.turn() and r.played == []
    assert "no endless results of old" in store.runner()["blocked"][job["id"]]


def test_results_from_before_a_change_do_not_count_after_it(store, monkeypatch):
    p = store.conf["protocol"] = {k: dict(v) for k, v in store.conf["protocol"].items()}
    p["duel"]["since"] = p["endless"]["since"] = "fix"
    p["endless"]["seeds_from"] = ["base/endless"]
    monkeypatch.setattr(store, "era", lambda pid, commit: int(
        bool(p[pid].get("since")) and commit == "new"))
    [base, _] = store.add("duel", "runs/new")
    store.edit(base["id"], commit="old")
    store.save_state({**store.job(base["id"]), "status": "done", "results": ["base/smoke"]})
    assert store.results("old", "duel", "old") and not store.results("old", "duel", "new")
    [job] = store.add("endless", "runs/new")
    r = Fake(store, [])
    for commit, compared in (("old", 1), ("new", 0)):
        store.edit(job["id"], commit=commit)
        j = store.job(job["id"])
        assert len(store.baseline("old", j)) == compared
        assert store.seeds(j) == [store.root / "base" / "endless"] and r.ready(j)
    own = {**j, "policy": "runs/old/best.npz", "against": []}
    assert store.seeds(own) and not store.seeds({**own, "commit": "old"})


def _knows(root, flag):
    (root / "eval" / "run_eval.py").write_text(f'p.add_argument("{flag}")', encoding="utf-8")


def test_real_command_lines(store, tmp_path):
    suite = tmp_path / "eval" / "suites" / "s.toml"
    suite.parent.mkdir(parents=True)
    suite.write_text("\n".join(f'[[challenge]]\nid = "g{g}-{n}"\ngauntlet = "g{g}"\nleg = {n}'
                               for g in (1, 2, 3) for n in range(1, 9)))
    r = Q.Runner(store)
    rows = [{"challenge": f"g1-{n}", "gauntlet": "g1", "leg": n, "outcome": o}
            for n, o in ((1, "success"), (2, "death"))]
    rows += [{"challenge": "g2-1", "gauntlet": "g2", "leg": 1, "outcome": "success"}]
    _dump(tmp_path / "part", rows)
    [_, job] = store.add("duel", "runs/new", ["beams"], units=2)
    job = {**store.job(job["id"]), "results": ["part"]}
    argv = r.argv(job, tmp_path)
    assert "eval.run_rooms" in argv and "--beams" in argv
    assert argv[argv.index("--start") + 1] == "9"          # g2 again, from its first room
    [e] = store.add("endless", "runs/new")
    e = {**store.job(e["id"]), "results": ["part"], "done": 12}
    argv = r.argv(e, tmp_path)
    assert argv[argv.index("--seeds-from") + 1] == str(tmp_path / "base" / "endless")
    assert argv[argv.index("--except") + 1] == str(tmp_path / "part")
    assert argv[argv.index("--seeds") + 1] == "18" and "--played" not in argv
    _knows(tmp_path, "--played")                           # code that can count on
    argv = r.argv(e, tmp_path)
    assert argv[argv.index("--played") + 1] == "12"


def test_full_runs_match_the_baselines_strategy_layer(store, tmp_path):
    r = Q.Runner(store)
    [e] = store.add("endless", "runs/new")
    e = store.job(e["id"])
    code = tmp_path / "copy"
    (code / "eval").mkdir(parents=True)
    r.protocol(e)["abilities"] = False
    (code / "eval" / "run_eval.py").write_text("old code")
    assert "--no-abilities" not in r.argv(e, code)         # a commit from before the flag
    (code / "eval" / "run_eval.py").write_text('p.add_argument("--no-abilities")')
    assert "--no-abilities" in r.argv(e, code)
    r.protocol(e)["abilities"] = True
    assert "--no-abilities" not in r.argv(e, code)


def test_no_verdict_when_only_one_side_had_the_strategy_layer(tmp_path):
    from eval import verdict as V
    rows = [{"seed": f"S{i}", "outcome": "death", "stage_reached": 2 + i % 3} for i in range(6)]
    _dump(tmp_path / "a", rows)
    _dump(tmp_path / "b", [{**x, "abilities": True} for x in rows])
    _dump(tmp_path / "c", [{**x, "abilities": False} for x in rows])
    with pytest.raises(ValueError, match="strategy layer"):
        V.look([tmp_path / "a"], [tmp_path / "b"], 0.05)
    assert V.look([tmp_path / "a"], [tmp_path / "c"], 0.05).call == "unclear"


def test_the_strategy_layer_is_judged_against_the_same_fighter_without_it(tmp_path, store):
    store.conf = copy.deepcopy(CONF)
    store.conf["protocol"]["strategy"] = {**CONF["protocol"]["endless"], "id": "strategy",
                                          "versus": "endless", "units": 10, "looks": []}
    store.conf["fighter"]["new"] = {"id": "new", "policy": "runs/new/best.npz"}
    _dump(tmp_path / "off", [{**_floor(i, 3), "abilities": False} for i in range(30)])
    store.conf["fighter"]["old"]["results"]["endless"] = ["off"]
    [job] = store.add("strategy", "old")
    assert job["against"] == ["old"]
    argv = Q.Runner(store).argv(store.job(job["id"]), tmp_path)
    assert argv[argv.index("--seeds-from") + 1] == str(tmp_path / "off")
    assert "--no-abilities" not in argv
    _run(Fake(store, [{**_floor(i, 5 + i % 2), "abilities": True} for i in range(10)]))
    v = store.verdicts(job["id"])
    assert store.job(job["id"])["status"] == "done" and v["old"]["call"] == "better"


# ---------------------------------------------------------------- the protocols file

def _toml(conf):
    return "".join(f"[[{kind}]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in x.items()
                                              if k != "results")
                   for kind, all_ in conf.items() for x in all_.values())


def _from_file(store, tmp_path, monkeypatch):
    """A store that reads a protocols file of its own, and `edit(suite)` to change that file."""
    path = tmp_path / "protocols.toml"

    def edit(suite):
        conf = copy.deepcopy(CONF)
        conf["protocol"]["smoke"]["suite"] = suite
        path.write_text(_toml(conf))
        return path
    edit("s")
    monkeypatch.setattr(Q, "PROTOCOLS", path)
    monkeypatch.setattr(Q.protocols, "__defaults__", (path,))
    return Q.Store(store.home, store.root), edit


class Watching(Fake):
    """Notes the suite each job is started with."""

    def argv(self, job, code):
        self.suites = [*getattr(self, "suites", []), self.protocol(job)["suite"]]
        return super().argv(job, code)


def test_a_changed_protocol_reaches_the_next_job(store, tmp_path, monkeypatch):
    mine, edit = _from_file(store, tmp_path, monkeypatch)
    mine.add("smoke", "runs/new")
    mine.add("smoke", "runs/new")
    r = Watching(mine, [_room(i) for i in range(12)])
    _run(r)
    edit("other")
    _run(r)
    assert r.suites == ["s", "other"]


def test_a_playing_job_keeps_its_protocol_also_when_it_goes_on(store, tmp_path, monkeypatch):
    mine, edit = _from_file(store, tmp_path, monkeypatch)
    mine.add("smoke", "runs/new")
    r = Watching(mine, [_room(i) for i in range(12)], pace=0.1)
    during = []

    def look(job, p):                       # asked after each room
        if not during:
            edit("other")
            r.peers[0].store.reload()       # another game is about to start a job
            mine.give()
        during.append(r.protocol(job)["suite"])
        return False
    r.look = look
    r.peers = [Q.Runner(mine, game=2)]
    _run(r)
    assert 0 < mine.jobs()[0]["done"] < 12
    mine.resume()
    r.pace = 0.01
    _run(r)
    assert mine.jobs()[0]["status"] == "done"
    assert set(during) == {"s"} and r.suites == ["s", "s"]
    assert mine.conf["protocol"]["smoke"]["suite"] == "other"


def _half_played(store, tmp_path, monkeypatch):
    """A job stopped part-way by one runner, and the file changed before the next."""
    mine, edit = _from_file(store, tmp_path, monkeypatch)
    [job] = mine.add("smoke", "runs/new")
    r = Watching(mine, [_room(i) for i in range(12)], pace=0.1)
    r.look = lambda job, p: mine.give() or False
    _run(r)
    assert 0 < mine.job(job["id"])["done"] < 12
    mine.resume()
    edit("other")
    return job["id"], edit


def _restarted(store):
    again = Q.Store(store.home, store.root)
    r = Watching(again, [_room(i) for i in range(12)])
    _run(r)
    assert again.jobs()[0]["status"] == "done"
    return r


def test_a_half_played_job_keeps_its_protocol_after_a_restart(store, tmp_path, monkeypatch):
    jid, _ = _half_played(store, tmp_path, monkeypatch)
    assert store.job(jid)["as_started"]["suite"] == "s"
    assert _restarted(store).suites == ["s"]


def test_a_half_played_job_without_a_recorded_protocol_goes_by_the_file(store, tmp_path,
                                                                        monkeypatch):
    jid, edit = _half_played(store, tmp_path, monkeypatch)
    path = store.home / "state" / f"{jid}.json"     # as an older runner left it
    state = json.loads(path.read_text())
    state.pop("as_started", None)
    path.write_text(json.dumps(state))
    assert _restarted(store).suites == ["other"]
    assert store.job(jid)["as_started"]["suite"] == "other"


def test_a_job_with_nothing_played_takes_the_current_protocol(store, tmp_path, monkeypatch):
    mine, edit = _from_file(store, tmp_path, monkeypatch)
    [job] = mine.add("smoke", "runs/new")
    mine.save_state(mine.job(job["id"]) | {"as_started": mine.conf["protocol"]["smoke"]})
    edit("other")
    assert _restarted(store).suites == ["other"]
    assert store.job(job["id"])["as_started"]["suite"] == "other"


def test_a_job_is_judged_by_the_protocol_it_was_played_by(store):
    [job] = store.add("smoke", "runs/new")
    _run(Fake(store, [_room(i) for i in range(12)]))
    store.conf = copy.deepcopy(CONF)
    store.conf["protocol"]["smoke"]["title"] = "Changed since"
    Q.judge_again(store, job["id"])
    assert (store.home / "verdicts" / f"{job['id']}.md").read_text().startswith("# Room check")


@pytest.mark.parametrize("bad", ['[[protocol]]\nid = "smo', '[[protocol]]\nid = "smoke"\n', ""])
def test_a_protocols_file_that_cannot_be_used_is_not_taken_up(store, tmp_path, monkeypatch,
                                                              capsys, bad):
    mine, edit = _from_file(store, tmp_path, monkeypatch)
    [job] = mine.add("smoke", "runs/new")
    edit("s").write_text(bad)
    r = Watching(mine, [_room(i) for i in range(12)])
    _run(r, 2)
    assert mine.job(job["id"])["status"] == "done" and r.suites == ["s"]
    assert capsys.readouterr().out.count("can't use protocols.toml") == 1
    edit("other")
    assert "changed" in mine.reload() and mine.conf["protocol"]["smoke"]["suite"] == "other"


def test_port_busy_sees_a_listener():
    with socket.create_server(("127.0.0.1", 0)) as s:
        assert Q.port_busy(s.getsockname()[1])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert not Q.port_busy(free)


# ---------------------------------------------------------------- the committed protocols

def test_protocols_are_complete_and_their_suites_exist():
    conf = Q.protocols()
    Q.check(conf, [])                       # or the runner would never take up an edit
    for p in conf["protocol"].values():
        if p["runner"] == "sim":
            assert p["measure"] == "sim" and set(p["margin"]) == {"rooms_cleared", "clear_rate"}
            continue
        assert p["measure"] in (*V.JUDGES, "trial") and p["runner"] in ("rooms", "floors")
        for key in ("line", "guard"):
            assert p.get(key, "stage") in BY_KEY
        with open(Q.ROOT / "eval" / "suites" / f"{p['suite']}.toml", "rb") as f:
            suite = tomllib.load(f)
        assert suite["name"] == p["suite"]
        n = len({c.get("gauntlet", c["id"]) for c in suite.get("challenge", [])})
        assert p["units"] == n if n else p["units"] <= suite["random_seeds"]
        if looks := p.get("looks"):
            assert looks[-1][0] == p["units"] and [x for _, x in looks] == sorted(
                x for _, x in looks)
    for plan in conf["plan"].values():
        assert set(plan["steps"]) <= set(conf["protocol"])


def test_looks_keep_false_alarms_at_five_percent():
    import numpy as np
    p = Q.protocols()["protocol"]["endless"]
    z = np.random.default_rng(0).normal(size=(200_000, p["units"])).cumsum(1)
    alarm = np.zeros(len(z), bool)
    from statistics import NormalDist
    for n, limit in p["looks"]:
        alarm |= np.abs(z[:, n - 1]) / n ** 0.5 > NormalDist().inv_cdf(1 - limit / 2)
    assert 0.045 < alarm.mean() < 0.053


def test_verdict_words():
    row = {"name": "rooms", "digits": 1, "better": 1, "base": 4.0, "cand": 4.5, "diff": 0.5,
           "lo": -0.3, "hi": 1.3, "p": 0.2}
    assert V.direction(row) == "unclear"
    assert "between 0.3 worse and 1.3 better" in V._say(row, "unclear", 0.05)
    assert V.direction({**row, "p": 0.01}) == "better"
    assert V.direction({**row, "p": 0.01, "better": -1}) == "worse"


def test_power_uses_the_paired_spread(tmp_path):
    _dump(tmp_path / "a", [_floor(i, i % 6 + 1) for i in range(40)])
    _dump(tmp_path / "b", [_floor(i, i % 6 + 1 + i % 2) for i in range(40)])
    sd, unit = power.spread([tmp_path / "a"], [tmp_path / "b"])
    assert "same seeds" in unit and sd == pytest.approx(0.5, abs=0.02)
    assert power.shown(sd, 100) == pytest.approx(0.14, abs=0.01)


def test_add_help_names_every_protocol_and_plan(capsys):
    with pytest.raises(SystemExit):
        Q.main(["add", "--help"])
    said = capsys.readouterr().out
    conf = Q.protocols()
    assert all(i in said for i in [*conf["protocol"], *conf["plan"]])
