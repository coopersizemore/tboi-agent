"""Dashboard (ui/): command registry, job manager, session analysis, API."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path, PureWindowsPath

import pytest

from bridge.logger import DemoLogger
from bridge.schema import SCHEMA_VERSION
from bridge.server import Bridge
from tests.fixtures import npc, raw_obs
from ui import analysis, catalog, commands, jobs
from ui.commands import BY_ID, COMMANDS, ROOT, Command, build_argv, display

# ---------------------------------------------------------------- registry

def test_every_command_module_exists_and_knows_its_flags():
    """The registry drifts silently if a CLI renames a flag; check the source."""
    policy_src = (ROOT / "agent" / "policy_combat.py").read_text(encoding="utf-8")
    for cmd in COMMANDS:
        if cmd.module is None or cmd.module in ("pytest", "ruff"):
            continue
        spec = importlib.util.find_spec(cmd.module)
        assert spec is not None and spec.origin, cmd.module
        src = Path(spec.origin).read_text(encoding="utf-8") + policy_src
        for p in cmd.params:
            if p.flag:
                assert f'"{p.flag}"' in src, f"{cmd.id}: {p.flag} not in {cmd.module}"


def test_display_matches_the_cli_and_skips_defaults():
    agent = BY_ID["agent"]
    v = {"task": "fight", "mode": "control", "policy": "runs/x/policy.npz", "sample": True,
         "seed": "0", "no_log": False}
    assert display(agent, v) == ("python -m agent.run --task fight "
                                 "--policy runs/x/policy.npz --sample")
    argv = build_argv(agent, v)
    assert argv[:4] == [sys.executable, "-u", "-m", "agent.run"]
    assert argv[4:] == ["--task", "fight", "--policy", "runs/x/policy.npz", "--sample"]


def test_required_and_multi_params():
    with pytest.raises(ValueError):
        build_argv(BY_ID["dataset"], {"paths": ["data/demos"], "name": ""})
    with pytest.raises(ValueError):
        build_argv(BY_ID["perf"], {"sessions": []})
    assert display(BY_ID["aggregate"], {"runs": ["a", "b"], "vs": ["c"]}) == \
        "python -m eval.aggregate a b --vs c"


def test_wsl_command_runs_in_the_repo_with_repeated_set_flags():
    argv = build_argv(BY_ID["bc"], {"data": "data/bc/m3", "name": "r1",
                                    "set": "train.lr=3e-4\n\ntrain.epochs=5\n"})
    assert argv[:3] == ["wsl", "-d", commands.WSL_DISTRO]
    script = argv[-1]
    assert script.startswith(f"cd {shlex.quote(commands.wsl_path(ROOT))} && ")
    # The Windows checkout maps to WSL's /mnt/<drive>; Linux paths pass through.
    assert commands.wsl_path(PureWindowsPath(r"C:\Users\me\repo")) == "/mnt/c/Users/me/repo"
    assert commands.wsl_path(Path("/home/me/repo")) == "/home/me/repo"
    assert "-m train.bc --data data/bc/m3 --name r1 --set train.lr=3e-4 --set train.epochs=5" \
        in script


# ---------------------------------------------------------------- jobs

ECHO = r"""
import sys
print("listening on 127.0.0.1:8123", flush=True)
print("mod connected from x", flush=True)
print("updates/s 30.0 steps/s 15.0", flush=True)
for line in sys.stdin:
    line = line.strip()
    if line == "quit":
        print("bye", flush=True)
        break
    print("echo " + line, flush=True)
"""


@pytest.fixture
def manager(tmp_path, monkeypatch):
    for cid, game in (("echo", True), ("echo2", True)):
        monkeypatch.setitem(BY_ID, cid, Command(cid, cid, "Test", "", game=game, stdin=True,
                                                argv=[sys.executable, "-u", "-c", ECHO]))
    monkeypatch.setattr(catalog, "snapshot", lambda: {})
    m = jobs.JobManager(tmp_path / "jobs")
    yield m
    m.stop_all()


def _wait(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_job_streams_output_takes_stdin_and_quits_cleanly(manager, tmp_path):
    job = manager.start("echo", {})
    assert _wait(lambda: job.game_state == "connected")
    assert _wait(lambda: job.status_line.startswith("updates/s"))
    manager.send(job.id, "hello")
    assert _wait(lambda: "echo hello" in job.lines)
    # the stats line is the status, not the log (except one sample)
    assert sum(ln.startswith("updates/s") for ln in job.lines) <= 1
    lines, nxt = job.lines_since(0)
    assert lines[0].startswith("$ ") and nxt == len(job.lines)
    manager.stop(job.id)
    assert _wait(lambda: job.state == "stopped")
    assert "bye" in job.lines and job.returncode == 0
    log = (tmp_path / "jobs" / f"{job.id}.log").read_text(encoding="utf-8")
    assert "echo hello" in log
    hist = manager.history()
    assert hist[0]["id"] == job.id and hist[0]["state"] == "stopped"


def test_only_one_game_job_at_a_time(manager):
    manager.start("echo", {})
    with pytest.raises(RuntimeError, match="already using the game"):
        manager.start("echo2", {})


def test_history_marks_jobs_lost_when_the_dashboard_died(manager, tmp_path):
    (tmp_path / "jobs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "jobs" / "20260101-000000-x.json").write_text(
        '{"id": "20260101-000000-x", "state": "running", "started": 1}', encoding="utf-8")
    assert manager.history()[-1]["state"] == "lost"


# ---------------------------------------------------------------- analysis, API

def _session(root: Path, name="s") -> Path:
    log = DemoLogger(root, session=name)
    b = Bridge(mode="record", logger=log)
    b.handle({"v": SCHEMA_VERSION, "t": "hello", "mod_version": "0.3.2"})
    b.handle({"v": SCHEMA_VERSION, "t": "event", "name": "game_started", "seed": "AAAA BBBB",
              "continued": False})
    for step in range(6):
        msg = raw_obs(step=step, frame=2 * step, npcs=[npc(9, 4)])
        if step:
            del msg["room"]["grid"]
        b.handle(msg)
        if step == 3:
            b.handle({"v": SCHEMA_VERSION, "t": "event", "name": "damage", "amount": 1,
                      "flags": 0, "source_type": 9, "source_variant": 0, "tier": "low"})
    log.close()
    return root / name


def test_analysis_counts_hits_and_actions_and_caches(tmp_path):
    s = _session(tmp_path)
    a = analysis.analyze(s)
    assert a["summary"]["steps"] == 6 and a["summary"]["hits"] == 1
    assert a["summary"]["mod"] == "0.3.2" and a["summary"]["episodes"] == 1
    assert a["hits"][0]["i"] == 3 and a["hits"][0]["player"] == "human"
    assert [e["kind"] for e in a["timeline"]].count("hit") == 1
    assert a["actions"]["human"]["n"] == 6
    assert analysis.cached_summary(s) == a["summary"]


def test_eval_setup_steps_are_not_credited_to_the_scripted_fighter(tmp_path):
    """A policy room eval: steps the eval harness drives (debug {"room_eval": ...})
    are setup, not "scripted"; only the policy's steps count as played."""
    from bridge.server import Controller

    class FakeEval(Controller):
        def __init__(self):
            self.n = 0

        def act(self, msg, step):
            self.n += 1
            return 0, 0

        def debug(self):
            if self.n <= 2 or self.n > 5:
                return {"room_eval": "next" if self.n <= 2 else "done"}
            return {"task": "fight", "mode": "combat", "low": "ppo-x"}

    log = DemoLogger(tmp_path, session="s")
    b = Bridge(mode="control", controller=FakeEval(), logger=log)
    b.handle({"v": SCHEMA_VERSION, "t": "hello", "mod_version": "0.3.2"})
    for step in range(9):
        msg = raw_obs(step=step, frame=2 * step, npcs=[npc(9, 4)])
        msg["mode"] = "control"
        if step:
            del msg["room"]["grid"]
        b.handle(msg)
    log.close()
    a = analysis.analyze(tmp_path / "s")
    assert a["summary"]["players"] == {"ppo-x": 3}
    assert a["summary"]["setup_steps"] == 6
    assert set(a["actions"]) == {"ppo-x"}


def test_api_serves_commands_sessions_replay_and_refuses_outside_paths(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from ui.server import create_app
    _session(tmp_path / "data" / "demos", "20260101-000000")
    monkeypatch.setattr(catalog, "ROOT", tmp_path)
    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs")))

    assert "Isaac Agent" in client.get("/").text
    # scripts sit under a versioned path, so a stored copy of an older one is never used
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    app_js = re.search(r'src="(/static/[0-9a-f]{10}/)app\.js"', page.text)
    for name in ("app.js", "charts.js", "style.css"):
        assert client.get(app_js[1] + name).status_code == 200
    cmds = client.get("/api/commands").json()
    assert {c["id"] for c in cmds["commands"]} >= {"bridge", "agent", "rooms", "bc"}
    r = client.post("/api/preview", json={"command": "rooms", "values": {"human": True}}).json()
    assert r["display"] == "python -m eval.run_rooms --human"

    sessions = client.get("/api/sessions").json()["sessions"]
    assert [s["path"] for s in sessions] == ["data/demos/20260101-000000"]
    rp = client.get("/api/session/replay",
                    params={"path": "data/demos/20260101-000000", "start": 2, "steps": 2}).json()
    assert len(rp["frames"]) == 2 and rp["start"] == 2
    assert client.get("/api/session/analysis",
                      params={"path": "data/demos/../../.."}).status_code == 400
    assert client.post("/api/jobs", json={"command": "nope"}).status_code == 400


def test_evals_carry_their_suite_and_compare_refuses_to_mix_suites(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from ui.server import create_app
    row = {"hits": {}, "hits_total": 0, "hits_per_room": 0, "rooms_entered": 1,
           "floors_cleared": 0, "stage_reached": 1, "counts": {}, "outcome": "success",
           "seed": "r001", "challenge": "r001"}
    res = tmp_path / "eval" / "results"
    for name, suite in (("20260101-000001", "rooms"), ("20260101-000002", "rooms"),
                        ("20260101-000003", "rooms-wide")):
        (res / name).mkdir(parents=True)
        (res / name / "results.jsonl").write_text(json.dumps(row | {"suite": suite}))
    monkeypatch.setattr(catalog, "ROOT", tmp_path)
    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs")))

    evals = {e["name"]: e for e in client.get("/api/evals").json()}
    assert evals["20260101-000003"]["suite"] == "rooms-wide"
    matrix = analysis.room_matrix(list(evals.values()),
                                  {e["path"]: catalog.read_results(res / e["name"])
                                   for e in evals.values()})
    assert set(matrix) == {"rooms", "rooms-wide"}   # r001 of each suite kept apart

    same = client.post("/api/evals/compare", json={
        "base": ["eval/results/20260101-000001"], "vs": ["eval/results/20260101-000002"]})
    assert same.status_code == 200 and same.json()["suite"] == "rooms"
    mixed = client.post("/api/evals/compare", json={
        "base": ["eval/results/20260101-000001"], "vs": ["eval/results/20260101-000003"]})
    assert mixed.status_code == 400 and "different room suites" in mixed.json()["detail"]


def _floor_results(root: Path, name: str, fighter: str, stages: dict[str, int], **extra) -> None:
    d = root / "eval" / "results" / name
    d.mkdir(parents=True)
    rows = [{"seed": seed, "outcome": "death", "stage_reached": st, "floors_cleared": st - 1,
             "rooms_entered": 10 * st, "hits_total": st, "half_hearts_lost": st, "hits": {},
             "hits_per_room": 0.1, "counts": {}, "wall_s": 60, "suite": "endless",
             "low_level": fighter, "abilities": False} | extra for seed, st in stages.items()]
    (d / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")


def test_groups_pool_a_bots_folders_and_compare_says_which_is_better(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from eval import evalq
    from tests.test_evalq import CONF
    from ui import groups
    from ui.server import create_app
    monkeypatch.setattr(catalog, "ROOT", tmp_path)
    monkeypatch.setattr(groups, "eval_name", lambda d, rows: rows[0]["suite"])
    seeds = [f"S{i:03}" for i in range(20)]
    _floor_results(tmp_path, "20260101-000001-old-endless", "old", {s: 2 for s in seeds})
    # The new bot was interrupted after 12 runs: two folders, one eval.
    new = {s: 4 + i % 3 for i, s in enumerate(seeds)}
    _floor_results(tmp_path, "20260102-000001-new", "new", dict(list(new.items())[:12]))
    _floor_results(tmp_path, "20260102-000002-new", "new", dict(list(new.items())[12:]))
    _floor_results(tmp_path, "20260103-000001-new", "new", {"S000": 9}, abilities=True)
    conf = CONF | {"protocol": {k: p | {"question": "?"} for k, p in CONF["protocol"].items()}}
    store = evalq.Store(tmp_path / "q", tmp_path, conf)
    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs", store), store))

    got = client.get("/api/groups").json()
    by = {(g["fighter"], g["layer"]): g for g in got["groups"]}
    assert set(by) == {("old", False), ("new", False), ("new", True)}
    assert by["new", False]["n"] == 20 and len(by["new", False]["paths"]) == 2
    assert by["old", False]["main"] == 2 and by["old", False]["reached"]["2"] == 20
    a, b = by["old", False]["id"], by["new", False]["id"]

    c = client.get("/api/compare", params={"a": a, "b": b}).json()
    assert c["verdict"]["call"] == "better" and len(c["pairs"]) == 20
    assert client.get("/api/compare", params={"a": b, "b": a}).json()["verdict"]["call"] == "worse"

    d = client.get("/api/group", params={"id": b}).json()
    assert len(d["rows"]) == 20
    assert client.get("/api/group", params={"id": "nope"}).status_code == 404

    checks = client.get("/api/checks", params={"fighter": "new"}).json()
    assert {p["id"] for p in checks["protocols"]} == set(CONF["protocol"])
    labels = client.get("/api/options").json()["labels"]
    assert labels["eval/results/20260102-000001-new"].startswith("new · endless")


def test_analyses_offered_for_an_eval_fill_in_a_parameter_that_exists():
    offered = [c for c in COMMANDS if c.about]
    assert offered
    for c in offered:
        assert c.about["param"] in {p.name for p in c.params}, c.id
        assert set(c.about["kinds"]) <= {"floors", "gauntlet", "rooms"}, c.id


def test_unique_evals_counts_a_baselined_run_once():
    res = {"name": "20261218-125305", "group": "results"}
    base = {"name": "20261218-125305", "group": "baseline: rooms-scripted"}
    other = {"name": "20261218-231909-m3", "group": "results"}
    out = catalog.unique_evals([res, other, base])
    assert [e["group"] for e in out if e["name"] == res["name"]] == [base["group"]]
    assert len(out) == 2


GIT_UNDER_PIPE = r"""
import sys, threading, time
sys.path.insert(0, ".")
from tools.provenance import git_rev
threading.Thread(target=lambda: sys.stdin.readline(), daemon=True).start()  # like the bridge
time.sleep(0.3)
t = time.time()
print("rev", git_rev(), round(time.time() - t, 2), flush=True)
"""


def test_git_rev_does_not_hang_under_a_dashboard_stdin_pipe():
    """A room eval froze after its first clear when launched from the dashboard:
    git couldn't start while the bridge's stdin thread held a read on the pipe."""
    import subprocess
    import threading
    p = subprocess.Popen([sys.executable, "-u", "-c", GIT_UNDER_PIPE], cwd=ROOT,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    got: list[str] = []
    reader = threading.Thread(target=lambda: got.append(p.stdout.readline()), daemon=True)
    reader.start()
    reader.join(timeout=20)
    p.kill()
    assert got and got[0].startswith("rev "), "git rev-parse hung under a stdin pipe"
    assert float(got[0].split()[-1]) < 8


def test_fighters_list_runs_by_algo_with_archived_last(tmp_path, monkeypatch):
    import json
    import os
    monkeypatch.setattr(catalog, "ROOT", tmp_path)
    for rel_dir, cfg, t in (("runs/bc-new", {"data": {}}, 30),
                            ("runs/ppo-a", {"ppo": {"total_steps": 10}}, 20),
                            ("runs/_archive/schema-v5/bc-old", {"data": {}}, 40)):
        d = tmp_path / rel_dir
        d.mkdir(parents=True)
        (d / "config.json").write_text(json.dumps(cfg))
        os.utime(d / "config.json", (t, t))
    (tmp_path / "runs/ppo-a/metrics.jsonl").write_text(
        "".join(json.dumps({"steps": s, "clear_rate": c}) + "\n" for s, c in ((5, .5), (10, .8))))
    f = catalog.fighters()
    assert [x["name"] for x in f] == ["human", "scripted", "bc-new", "ppo-a", "bc-old"]
    assert [x["algo"] for x in f][2:] == ["bc", "ppo", "bc"] and f[-1]["archived"]
    ppo = next(r for r in catalog.runs() if r["name"] == "ppo-a")
    assert ppo["algo"] == "ppo" and ppo["ppo"]["steps"] == 10 and ppo["ppo"]["clear_rate"] == 0.8


def test_archived_items_leave_the_lists_and_show_in_their_own_section(tmp_path, monkeypatch):
    """tools.archive moves a run, a dataset and a session copy: the dashboard's
    lists drop them, /api/archived lists them with the reason, and their details
    (run page, session analysis) still open. A job doesn't report _archive as output."""
    from fastapi.testclient import TestClient

    from tests.test_archive import _policy
    from tools import archive
    from ui.server import create_app
    old = SCHEMA_VERSION - 1
    _policy(tmp_path / "runs" / "old" / "policy.npz", 5)         # v6 and later upgrade
    (tmp_path / "runs" / "old" / "config.json").write_text('{"name": "old"}')
    (tmp_path / "data" / "bc" / "ds-old").mkdir(parents=True)
    (tmp_path / "data" / "bc" / "ds-old" / "summary.json").write_text(
        json.dumps({"schema_version": old, "sessions": []}))
    demos = tmp_path / "data" / "demos"
    _session(demos, "20260101-000000")
    _session(demos, f"20260101-000000-v{old}")
    monkeypatch.setattr(catalog, "ROOT", tmp_path)
    before = catalog.snapshot()
    archive.main(["--apply"], root=tmp_path)
    assert catalog.new_outputs(before, catalog.snapshot()) == []     # not "new run: _archive"

    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs")))
    assert client.get("/api/runs").json() == []
    assert client.get("/api/datasets").json() == []
    assert [s["name"] for s in client.get("/api/sessions").json()["sessions"]] == \
        ["20260101-000000"]
    arch = client.get("/api/archived").json()
    run = arch["runs"][0]
    assert run["label"] == "old" and run["name"] == "_archive/schema-v5/old"
    assert "won't load" in run["reason"] and run["archived"]
    assert arch["datasets"][0]["name"] == "ds-old" and arch["datasets"][0]["schema"] == old
    sess = arch["sessions"][0]
    assert sess["kind"] == "demos" and sess["name"] == f"20260101-000000-v{old}"
    assert client.get("/api/run", params={"name": run["name"]}).json()["name"] == "old"
    assert client.get("/api/session/analysis", params={"path": sess["path"]}).status_code == 200


def test_queue_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from eval import evalq
    from tests.test_evalq import CONF
    from ui.server import create_app
    (tmp_path / "runs" / "new").mkdir(parents=True)
    (tmp_path / "runs" / "new" / "best.npz").write_bytes(b"x")
    monkeypatch.setattr(evalq, "git", lambda *a, **kw: "abc1234")
    started = []
    monkeypatch.setattr(evalq, "start_runner", started.append)
    store = evalq.Store(tmp_path / "q", tmp_path, CONF)
    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs", store), store))

    def do(path, **body):
        return client.post(f"/api/queue/{path}", json=body)

    assert do("add", what="smoke", policy="runs/none").status_code == 400
    ids = [do("add", what="smoke", policy="runs/new").json()["added"][0] for _ in range(2)]
    assert do("job", id=ids[1], do="up").status_code == 200
    assert do("job", id=ids[0], do="hold").status_code == 200
    q = client.get("/api/queue").json()
    assert [(j["id"], j["hold"]) for j in q["jobs"]] == [(ids[1], False), (ids[0], True)]
    assert q["jobs"][0]["minutes_left"] == 12 and q["jobs"][0]["title"] == "Room check"
    assert do("job", id="nope", do="hold").status_code == 404
    assert do("job", id=ids[0], do="explode").status_code == 400
    do("game", do="give")
    assert client.get("/api/queue").json()["settings"] == {"paused": True, "give": "after_run"}
    do("game", do="resume")
    do("game", do="start")
    assert len(started) == 1
    # While the queue plays, the page's own game commands are refused.
    evalq.write_json(store.home / "runner.json", {"time": time.time(), "state": "playing"})
    r = client.post("/api/jobs", json={"command": "floors", "values": {}})
    assert r.status_code == 400 and "queue" in r.json()["detail"]
    # The other game is free, and can be given and taken back by itself.
    assert [g["game"] for g in client.get("/api/queue").json()["games"]] == [1, 2, 3, 4]
    do("game", do="give", game=2)
    assert store.settings(2)["paused"] and not store.settings(1)["paused"]
    assert do("game", do="give", game=5).status_code == 400
    assert display(BY_ID["rooms"], {"game": "2"}) == "python -m eval.run_rooms --game 2"


def test_a_changed_protocols_file_shows_without_a_restart(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from eval import evalq
    from tests.test_evalq import CONF, _toml
    from ui.server import create_app
    (tmp_path / "runs" / "new").mkdir(parents=True)
    (tmp_path / "runs" / "new" / "best.npz").write_bytes(b"x")
    monkeypatch.setattr(evalq, "git", lambda *a, **kw: "abc1234")
    path = tmp_path / "protocols.toml"

    def write(units, when):
        conf = CONF | {"protocol": CONF["protocol"] | {
            "smoke": CONF["protocol"]["smoke"] | {"units": units}}}
        path.write_text(_toml(conf))
        os.utime(path, (when, when))        # two writes within a tick would look alike
    write(12, 1000)
    monkeypatch.setattr(evalq, "PROTOCOLS", path)
    monkeypatch.setattr(evalq.protocols, "__defaults__", (path,))
    store = evalq.Store(tmp_path / "q", tmp_path)
    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs", store), store))
    reads = []
    real = store.reload
    monkeypatch.setattr(store, "reload", lambda: reads.append(1) or real())

    def units():
        got = client.get("/api/queue").json()
        return next(p["units"] for p in got["protocols"] if p["id"] == "smoke")

    def added():
        r = client.post("/api/queue/add", json={"what": "smoke", "policy": "runs/new"})
        return store.job(r.json()["added"][0])["units"]

    assert units() == 12 and not reads                    # an unchanged file isn't read again
    write(7, 2000)
    assert added() == 7 and units() == 7 and len(reads) == 1
    path.write_text('[[protocol]]\nid = "smo')            # half written, or a mistake
    assert units() == 7 and added() == 7
    write(9, 3000)
    assert units() == 9


def test_queue_live_has_the_numbers_so_far_and_the_run_in_progress(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from eval import evalq
    from tests.test_evalq import CONF
    from ui.server import create_app
    (tmp_path / "runs" / "new").mkdir(parents=True)
    (tmp_path / "runs" / "new" / "best.npz").write_bytes(b"x")
    monkeypatch.setattr(evalq, "git", lambda *a, **kw: "abc1234")
    store = evalq.Store(tmp_path / "q", tmp_path, CONF)
    client = TestClient(create_app(jobs.JobManager(tmp_path / "jobs", store), store))
    jid = store.add("endless", "runs/new")[0]["id"]
    assert client.get("/api/queue/live").json() == {}            # nothing played yet

    name = "20260102-000001-new-endless"
    job = store.job(jid) | {"status": "running", "results": [f"eval/results/{name}"], "game": 1}
    store.save_state(job)
    (tmp_path / "eval" / "results" / name).mkdir(parents=True)
    d = client.get("/api/queue/live").json()[jid]                # before the first run ends
    assert d["n"] == 0 and d["main"] is None and d["latest"] == [] and "now" not in d

    (tmp_path / "eval" / "results" / name).rmdir()
    _floor_results(tmp_path, name, "new-no-abilities", {f"S{i}": 1 + i for i in range(7)})
    session = tmp_path / "data" / "eval" / name
    session.mkdir(parents=True)
    (session / "decisions.jsonl").write_text(
        json.dumps({"state": {"stage": 3, "health": 5}}) + '\n{"state": {"sta', encoding="utf-8")
    (session / "raw.jsonl.gz").write_bytes(b"")
    results = tmp_path / "eval" / "results" / name / "results.jsonl"
    os.utime(results, (1000, 1000))
    status = ("updates/s 28.0 | steps/s 15.0 | seed 8/30 6VTC N723 | [new] play/combat room 4 "
              "hits low:2,mid:1 -> door 1 (room 10) | logged 1954")
    evalq.write_json(store.home / "runner.json", {
        "time": time.time(), "state": "playing", "job": jid, "status": status})
    d = client.get("/api/queue/live").json()[jid]
    assert d["n"] == 7 and d["main"] == 4 and d["best"] == 7 and d["layer"] is False
    assert d["group"] == "endless~new~plain~abc1234"
    assert [r["seed"] for r in d["latest"]] == ["S6", "S5", "S4", "S3", "S2"]
    assert d["now"] == {"fps": 28.0, "what": "6VTC N723", "nr": 8, "hits": 3, "doing": "combat",
                        "stage": 3, "health": 5}
    # A choice from before the last result belongs to the run before.
    os.utime(session / "decisions.jsonl", (500, 500))
    assert "stage" not in client.get("/api/queue/live").json()[jid]["now"]


def test_live_reads_the_status_line_of_a_room_eval(tmp_path):
    from ui import groups
    status = ("updates/s 29.5 | run 1/3 g01-2 2/60 BOSS depth 4 s.boss.1 items 3 | running 12s "
              "hits 2 | play/combat room 0 hits low:2 | 5/6 cleared")
    assert groups._now(status, tmp_path, None) == {
        "fps": 29.5, "what": "g01-2", "boss": True, "hits": 2, "doing": "combat"}
