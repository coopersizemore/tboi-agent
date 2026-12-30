"""What the eval queue does by itself: parts, early looks, adoption, releases."""

import copy
import json
import subprocess
import threading
import time

import pytest

from eval import evalq as Q
from eval import fighters as F
from eval import trial
from eval import verdict as V
from tests.test_evalq import CONF, Fake, _dump, _floor, store  # noqa: F401 (a fixture)

FILE = """# notes stay
default = "old"          # why
references = ["v22"]

[[fighter]]
id = "old"
policy = "runs/old/best.npz"

[[fighter]]
id = "v22"
policy = "runs/v22/best.npz"
"""


@pytest.fixture
def auto(store, tmp_path, monkeypatch):  # noqa: F811
    """A store whose endless eval comes in three parts of 10 and adopts a clear winner."""
    conf = copy.deepcopy(CONF)
    conf["protocol"]["endless"] |= {"part": 10, "play_baseline": True, "since": ["fix"],
                                    "seeds_from": ["base/endless"]}
    conf["fighter"]["old"]["results"] = {}
    conf["fighter"]["v22"] = {"id": "v22", "policy": "runs/v22/best.npz"}
    conf |= {"against": ["old", "v22"], "adopt": {"protocol": "endless", "close": 0.15}}
    for run in ("v22", "ppo-v29-1m"):
        (tmp_path / "runs" / run).mkdir()
        (tmp_path / "runs" / run / "best.npz").write_bytes(run.encode())
    (tmp_path / "eval").mkdir(exist_ok=True)
    (tmp_path / "eval" / "fighters.toml").write_text(FILE, encoding="utf-8")
    store.conf = conf
    monkeypatch.setattr(trial, "check", lambda *a, **k: [])      # there are no logs here
    monkeypatch.setattr(Q.Store, "_has", lambda self, since, commit: True)
    return store


class BySeed(Fake):
    """Each policy reaches its own stage; every part plays its own seeds."""

    stages = {}

    def argv(self, job, code):
        seeds = [json.loads(x)["seed"] for x in
                 (self.store.seeds(job)[0] / "results.jsonl").read_text().splitlines()]
        n = self.stages[job["policy"]]
        self.plan = [{"seed": s, "outcome": "death", "stage_reached": n + int(s[-1]) % 2}
                     for s in seeds]
        argv = super().argv(job, code)
        plan = self.store.root / f"plan-{job['id']}.json"
        plan.write_text(json.dumps(self.plan))
        out = self.store.root / "eval" / "results" / f"{job['id']}-{job['done']}"
        argv[3], argv[-1] = str(out), str(plan)
        return argv


def _play(store, turns=20, **stages):  # noqa: F811
    r = BySeed(store, [], pace=0.001)
    r.stages = {f"runs/{k}/best.npz".replace("_", "-"): v for k, v in stages.items()}
    r._mods = {"abc1234": None}
    for _ in range(turns):
        if not r.turn():
            break
    return r


def _news(store):  # noqa: F811
    return [n["text"] for n in store.news()], [n["decide"] for n in store.news()]


def test_baseline_and_candidate_take_turns_in_parts(auto):
    jobs = auto.add("endless", "runs/new")
    assert [(j["policy"][5:8], j["part"], j["units"]) for j in jobs] == [
        ("old", 1, 10), ("new", 1, 10), ("old", 2, 10), ("new", 2, 10), ("old", 3, 10),
        ("new", 3, 10)]
    seeds = [json.loads(x)["seed"] for j in jobs[1::2] for x in
             (auto.seeds(auto.job(j["id"]))[0] / "results.jsonl").read_text().splitlines()]
    assert len(set(seeds)) == 30
    assert len(auto.wholes()) == 2 and auto.wholes()[1]["units"] == 30
    assert len(auto.add("endless", "runs/new")) == 3         # the baseline is queued already


def test_an_eval_stops_early_beside_its_baseline(auto):
    """The looks used to need a finished baseline, so they never happened beside a playing one."""
    auto.conf.pop("adopt")
    jobs = auto.add("endless", "runs/new")
    _play(auto, turns=2, old=3, new=9)
    mine = auto.job(jobs[1]["group"])
    assert "clearly better after 10" in mine["early"]
    assert mine["looked"] == 10
    base = auto.job(jobs[0]["group"])
    assert base["status"] == "queued" and not base["early"]  # the baseline is played out


def test_a_clear_winner_becomes_the_default_and_plays_what_it_skipped(auto, monkeypatch):
    commits = []
    monkeypatch.setattr(Q, "commit_file", lambda root, paths, text: commits.append(text))
    auto.add("endless", "runs/ppo-v29-1m")
    r = _play(auto, turns=2, old=3, ppo_v29_1m=9)
    text = (auto.root / "eval" / "fighters.toml").read_text(encoding="utf-8")
    c = F.load(auto.root / "eval" / "fighters.toml")
    assert (c["default"], c["references"]) == ("v29", ["old", "v22"])
    assert text.startswith("# notes stay") and "# why" in text and len(commits) == 1
    said, decide = _news(auto)
    assert "v29 is the new default fighter" in said[0] and "default old" in said[0]
    assert decide == [False]
    assert auto.wholes()[1]["status"] == "queued"            # parts 2 and 3 are back
    c["against"] = [c["default"], *c["references"]]
    auto.conf = auto.conf | {k: c[k] for k in ("fighter", "against")}
    for _ in range(10):
        r.turn()
    assert [j["done"] for j in auto.wholes()] == [30, 30]
    assert len(auto.results("v29", "endless", "abc1234")) == 3
    F.set_default("runs/old/best.npz", [], "undo", auto.root / "eval" / "fighters.toml")
    assert F.load(auto.root / "eval" / "fighters.toml")["default"] == "old"


def test_nothing_is_adopted_when_a_reference_is_clearly_ahead(auto, monkeypatch):
    monkeypatch.setattr(Q, "make_default", lambda *a: pytest.fail("adopted"))
    [job] = auto.add("smoke", "runs/new", against=[])
    whole = {**auto.job(job["id"]), "protocol": "endless", "against": ["old", "v22"]}
    row = {"diff": 1, "better": 1, "p": 0.01}
    v = {"call": "better", "text": "Good.", "main": row}
    Q.write_json(auto.home / "verdicts" / f"{job['id']}.json",
                 {"old": v, "v22": {**v, "call": "worse"}})
    Q.Runner(auto).act(whole)
    said, decide = _news(auto)
    assert "worse than v22" in said[0] and decide == [True]


@pytest.mark.parametrize("p,diff,decide", [(0.08, 1, True), (0.4, 1, False), (0.08, -1, False)])
def test_only_close_calls_go_to_the_user(auto, p, diff, decide):
    [job] = auto.add("smoke", "runs/new", against=[])
    whole = {**auto.job(job["id"]), "protocol": "endless", "against": ["old"]}
    Q.write_json(auto.home / "verdicts" / f"{job['id']}.json", {"old": {
        "call": "unclear", "text": "Unclear.", "main": {"diff": diff, "better": 1, "p": p}}})
    Q.Runner(auto).act(whole)
    assert _news(auto)[1] == [decide]


def test_two_games_share_an_eval_and_judge_it_once(auto, monkeypatch):
    monkeypatch.setattr(Q, "make_default", lambda *a: ("v29", "old"))
    auto.conf["protocol"]["endless"]["looks"] = [[30, 0.045]]
    jobs = auto.add("endless", "runs/new")
    judged = []
    rs = []
    for game in (1, 2):
        r = BySeed(auto, [], pace=0.002, game=game, is_open=lambda: True, in_a_run=lambda: True)
        r.stages = {"runs/old/best.npz": 3, "runs/new/best.npz": 4}
        r._mods = {"abc1234": None}
        rs.append(r)
        real = r.judge
        r.judge = lambda job, p, real=real: (judged.append(job["id"]), real(job, p))[1]

    def go(r):
        end = time.time() + 60
        while time.time() < end and any(j["status"] in Q.OPEN for j in auto.jobs()):
            if not r.turn():
                time.sleep(0.01)
    threads = [threading.Thread(target=go, args=(r,)) for r in rs]
    [t.start() for t in threads]
    [t.join() for t in threads]
    played = [i for r in rs for i in r.played]
    assert sorted(played) == sorted(j["id"] for j in jobs)   # each part once, by one game
    assert rs[0].played and rs[1].played
    assert auto.verdicts(jobs[1]["group"])["old"]["call"] == "better"
    assert judged.count(jobs[0]["group"]) == 1


def test_a_failed_trial_stops_the_plan_and_tells_the_user(auto, monkeypatch):
    auto.conf["protocol"]["trial"] = {**CONF["protocol"]["endless"], "id": "trial", "units": 3,
                                      "measure": "trial", "looks": []}
    auto.conf["protocol"]["trial"]["seeds_from"] = ["base/endless"]
    auto.conf["protocol"]["trial"]["since"] = ["fix"]
    auto.conf["plan"]["candidate"]["steps"] = ["trial", "endless"]
    monkeypatch.setattr(trial, "check", lambda *a, **k: [
        trial.Problem("abilities", "The strategy layer was off.")])
    jobs = auto.add("candidate", "runs/new")
    r = Fake(auto, [_floor(i, 3) for i in range(3)])
    r._mods = {"abc1234": None}
    for _ in range(10):
        r.turn()
    assert r.played == [jobs[0]["id"]]                       # not even the baseline's runs
    assert {auto.job(j["id"])["status"] for j in jobs[1:]} == {"skipped"}
    assert _news(auto)[1] == [True] and "strategy layer was off" in _news(auto)[0][0]


def test_each_part_of_a_long_eval_is_checked_too(auto, monkeypatch):
    monkeypatch.setattr(trial, "check", lambda *a, **k: [
        trial.Problem("cleared_fight", "62% fighting."), trial.Problem("stalled", "2 stuck.")])
    jobs = auto.add("endless", "old", against=[])
    _play(auto, turns=1, old=3)
    said, decide = _news(auto)
    assert len(said) == 1 and "62% fighting" in said[0] and "stuck" not in said[0] and decide[0]
    assert auto.job(jobs[1]["id"])["status"] == "queued"     # it goes on


def test_a_job_waits_for_the_mod_it_needs(auto, monkeypatch):
    from tools import mod_release
    monkeypatch.setattr(mod_release, "installed", lambda root: {"mod_version": "0.4.2"})
    monkeypatch.setattr(mod_release, "mod_version", lambda c, root: "0.4.3")
    monkeypatch.setattr(mod_release, "loads", lambda root: ("release", None))
    [job] = auto.add("smoke", "runs/new")
    r = Fake(auto, [])
    assert not r.turn() and "needs mod 0.4.3" in auto.runner()["blocked"][job["id"]]


# ---------------------------------------------------------------- from a recipe to the evals

def test_an_approved_recipe_is_trained_and_checked_with_nobody_stepping_in(auto, monkeypatch):
    from eval import gpu
    root, day = auto.root, time.strftime("%Y-%m-%d")
    auto.conf["protocol"]["sim"] = {
        "id": "sim", "title": "Sim", "unit": "comparisons", "units": 1, "minutes": 1,
        "runner": "sim", "measure": "sim", "margin": {"rooms_cleared": 0.25, "clear_rate": 0.03}}
    auto.conf["plan"]["candidate"]["steps"] = ["sim", "endless"]
    (root / "train").mkdir()
    recipe = f"""
[[recipe]]
id = "v30"
name = "ppo-v30-2m"
init = "default"
set = ["ppo.total_steps=2000000"]
changes = [{{ what = "a", since = {day} }}, {{ what = "b", since = {day} }}CHANGES]
APPROVED
"""

    def write(approved, third):
        (root / "train" / "recipes.toml").write_text(
            recipe.replace("APPROVED", f"approved = {day}" if approved else "")
            .replace("CHANGES", f', {{ what = "c", since = {day} }}' if third else ""))
    launched = []

    class Done:
        def poll(self):
            return 0

    def launch(script):
        text = script.read_text()
        launched.append("train.ppo" if "train.ppo" in text else "train.sim_eval")
        if launched[-1] == "train.ppo":
            run = root / "runs" / "ppo-v30-2m"
            run.mkdir()
            (run / "config.json").write_text('{"ppo": {"total_steps": 2000000}}')
            (run / "best.npz").write_bytes(b"new")
            (run / "summary.md").write_text("done")
        else:
            for kind, value in (("rooms", {"clear_rate": 0.8}),
                                ("sequences", {"rooms_cleared": 3.0})):
                (script.parent / f"{script.stem}.{kind}.json").write_text(
                    json.dumps({"policies": [value] * 3}))
        return Done()

    lane = gpu.Gpu(auto, root, launch=launch, poll=0)
    monkeypatch.setattr(lane, "alive", lambda pattern: False)
    monkeypatch.setattr(lane, "code", lambda commit: root)
    for approved, third in ((False, True), (True, False)):   # not approved; not a full batch
        write(approved, third)
        gpu.run(lane, once=True)
        assert launched == [] and "v30" in gpu.text(auto)
    write(True, True)
    gpu.run(lane, once=True)
    assert launched == ["train.ppo", "train.sim_eval"]
    jobs = auto.wholes()
    assert [(j["protocol"], j["status"]) for j in jobs] == [
        ("train", "done"), ("sim", "done"), ("endless", "queued"), ("endless", "queued")]
    assert jobs[1]["versus"][0] == "runs/old/best.npz"       # what it was trained from
    assert auto.verdicts(jobs[1]["id"])["sim"]["call"] == "unclear"
    assert "queued" in Q.text_overview(auto)
    r = Q.Runner(auto)
    r._mods = {"abc1234": None}
    assert r.pick()[0]["protocol"] == "endless"              # the games take it from here
    gpu.run(lane, once=True)
    assert len(launched) == 2


# ---------------------------------------------------------------- fights, not stage

def test_the_guard_turns_a_win_into_a_loss():
    line = {"key": "fights", "name": "lost per fight", "better": -1, "digits": 2, "base": 2.0,
            "cand": 1.0, "diff": -1.0, "lo": -1.5, "hi": -0.5, "p": 0.001}
    stage = {"key": "stage", "name": "stage reached", "better": 1, "digits": 2, "base": 6.0,
             "cand": 4.0, "diff": -2.0, "lo": -3.0, "hi": -1.0, "p": 0.001}
    v = V._guarded([stage, line], "fights", "stage", 0.045, "")
    assert v.call == "worse" and v.main is stage
    v = V._guarded([{**stage, "p": 0.3}, line], "fights", "stage", 0.045, "")
    assert v.call == "better" and v.lines[0] is line


# ---------------------------------------------------------------- releases, in a real repo

def _git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for d in ("agent", "mod", "eval", "bridge"):
        (tmp_path / d).mkdir()
    (tmp_path / "mod" / "main.lua").write_text('local MOD_VERSION = "1.0"\n'
                                               "local SCHEMA_VERSION = 8\n")
    (tmp_path / "bridge" / "schema.py").write_text("SCHEMA_VERSION = 8\n")
    (tmp_path / "agent" / "a.py").write_text("1")
    (tmp_path / "eval" / "fighters.toml").write_text(FILE)
    (tmp_path / "eval" / "releases.toml").write_text("# none yet\n")
    (tmp_path / ".gitignore").write_text("data/\nruns/\nbase/\n")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "one")
    first = _git(tmp_path, "rev-parse", "--short", "HEAD")
    for run in ("old", "v22", "new"):
        (tmp_path / "runs" / run).mkdir(parents=True)
        (tmp_path / "runs" / run / "best.npz").write_bytes(run.encode())
    _dump(tmp_path / "base", [_floor(i, 3) for i in range(20)])
    conf = {"protocol": {
        "endless": {**CONF["protocol"]["endless"], "since": [first, "release"], "units": 20,
                    "seeds_from": ["base"], "part": 10, "play_baseline": True},
        "release": {**CONF["protocol"]["endless"], "id": "release", "same_as": "endless",
                    "since": [first, "release"], "units": 20, "seeds_from": ["base"]},
        "trial": {**CONF["protocol"]["endless"], "id": "trial", "units": 3, "measure": "trial",
                  "since": [first, "release"], "seeds_from": ["base"]}},
        "plan": {"check-release": {"id": "check-release", "steps": ["trial", "release"]}},
        "fighter": F.load(tmp_path / "eval" / "fighters.toml")["fighter"],
        "against": ["old", "v22"]}
    return Q.Store(tmp_path / "data" / "evalq", tmp_path, conf), first


def _change(root, text):
    (root / "agent" / "a.py").write_text(text)
    _git(root, "commit", "-qam", text)
    return _git(root, "rev-parse", "--short", "HEAD")


def test_a_release_is_checked_against_the_one_before_and_is_the_new_baseline(repo):
    store, first = repo  # noqa: F811
    with pytest.raises(ValueError, match="nothing in the bot has changed"):
        Q.cut(store, test=False)
    before = Q.Store.add(store, "endless", "old")            # the default on the code before
    for j in before:
        store.save_state({**store.job(j["id"]), "status": "done", "results": ["base"]})
    second = _change(store.root, "two")
    rid, jobs = Q.cut(store, test=False)
    assert rid == "r1" and F.releases(store.root / "eval" / "releases.toml")[0]["mod"] == "1.0"
    assert (store.root / "data" / "mod" / "main.lua").exists()
    assert _git(store.root, "status", "--porcelain") == ""   # committed
    store.conf["releases"] = [second]
    store.remove(jobs[-1]["id"])
    store.remove(jobs[0]["id"])
    jobs = store.add("check-release", "default")
    assert {j["commit"] for j in jobs} == {second} and jobs[1]["against"] == ["old"]
    check = store.job(jobs[1]["id"])
    assert store.baseline("old", check) and not store.results("old", "endless", second)
    _change(store.root, "three")                             # merged later: not in the evals
    late = store.add("endless", "runs/new")
    assert {j["commit"] for j in late} == {second} and len(late) == 2      # baseline is queued
    store.save_state({**check, "status": "done", "results": ["base"]})
    assert store.results("old", "endless", second)
    [t] = store.add("trial", "runs/new", head=True)
    assert t["commit"] not in (first, second)
    with pytest.raises(ValueError, match="still have work"):
        Q.cut(store, test=False)


def test_a_policy_on_a_newer_schema_waits_for_a_release(repo):
    import numpy as np
    store, first = repo  # noqa: F811
    np.savez(store.root / "runs" / "new" / "best.npz",
             descriptor=json.dumps({"schema_version": 9}))
    with pytest.raises(ValueError, match="cut a release first"):
        store.add("endless", "runs/new")


# ---------------------------------------------------------------- the committed files

def test_the_committed_fighters_and_names():
    c = F.load()
    assert c["default"] == next(iter(c["fighter"])) and F.ANCHOR in c["fighter"]
    assert F.resolve("default") == c["fighter"][c["default"]]["policy"]
    assert F.resolve("runs/x/best.npz") == "runs/x/best.npz"
    assert F.new_id("runs/ppo-v27b-194m/best.npz", [], {}) == "v27b"
    assert F.new_id("runs/ppo-v28-600m/best.npz", ["beams"], c["fighter"]) == "v28-beams"
    assert F.new_id("runs/ppo-v28-900m/best.npz", [], c["fighter"]) == "ppo-v28-900m"
    conf = Q.protocols()
    assert Q.to_beat(conf)[0] == c["default"]
    assert conf["adopt"]["protocol"] in conf["protocol"]
