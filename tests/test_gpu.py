"""The queue's GPU lane (eval/gpu.py), with a fake process in place of WSL."""

import datetime as dt
import json
import os
import shlex

import numpy as np
import pytest

from eval import evalq as Q
from eval import gpu as G

CONF = {"protocol": {}, "plan": {}, "fighter": {"old": {"id": "old",
                                                        "policy": "runs/old/best.npz"}}}
TODAY = dt.date.today()
CHANGES = [{"what": f"c{i}", "since": TODAY.isoformat()} for i in range(3)]


def _recipe(**kw):
    return {"id": "v2", "name": "ppo-v2", "init": "default",
            "set": ["ppo.total_steps=600000000", "ppo.lr=1e-4"], "changes": CHANGES,
            "approved": TODAY.isoformat(), **kw}


def _policy(path, steps):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, descriptor=np.array(json.dumps({"meta": {"steps": steps}})))


class Proc:
    def poll(self):
        return 0


class Fake(G.Gpu):
    """A launch reads the script and does what the next of `plan` says."""

    def __init__(self, store, root, *plan):
        super().__init__(store, root, launch=self.run, poll=0)
        self.plan, self.ran, self.there, self.asked = list(plan), [], [], []
        self.hooked = []
        self.on_trained = self.hooked.append

    def code(self, commit):
        return self.root

    def alive(self, pattern):
        self.asked.append(pattern)
        return self.there.pop(0) if self.there else False

    def run(self, script):
        words = shlex.split(script.read_text(encoding="utf-8"))
        self.ran.append(words)
        self.plan.pop(0)(words)
        return Proc()


def _sets(words):
    return dict(words[i + 1].split("=", 1) for i, w in enumerate(words) if w == "--set")


def _train(root, steps, done=True):
    """A training run that got to `steps`, and finished or died there."""
    def act(words):
        name, sets = words[words.index("--name") + 1], _sets(words)
        run = root / "runs" / name
        run.mkdir(parents=True)
        ppo = {"total_steps": int(sets["ppo.total_steps"]), "lr": float(sets["ppo.lr"]),
               "anneal_lr": True, "value_warmup": 0}
        (run / "config.json").write_text(json.dumps({"ppo": ppo}))
        if steps:
            (run / "metrics.jsonl").write_text(json.dumps({"steps": steps}) + "\n")
            _policy(run / "policy.npz", steps)
            _policy(run / "best.npz", steps)
        if done:
            (run / "summary.md").write_text("x")
            os.utime(run / "summary.md")
    return act


def _sim(clear, per_run):
    """sim_eval's two files, for the policies in the order it was given them."""
    def act(words):
        outs = [words[i + 1] for i, w in enumerate(words) if w == "--json"]
        for out, key, values in zip(outs, ("clear_rate", "rooms_cleared"), (clear, per_run),
                                    strict=True):
            path = G.Path(out)
            if out.startswith("/mnt/"):
                path = G.Path(f"{out[5]}:{out[6:]}")
            path.write_text(json.dumps({"policies": [{key: v} for v in values]}))
    return act


def _add(store, jid, kind, order=1, **spec):
    Q.write_json(store.home / "jobs" / f"{jid}.json",
                 {"id": jid, "lane": "gpu", "kind": kind, "commit": "abc1234", "order": order,
                  "hold": False, "after": "", **spec})


@pytest.fixture
def store(tmp_path):
    _policy(tmp_path / "runs" / "old" / "best.npz", 1)
    _policy(tmp_path / "runs" / "new" / "best.npz", 1)
    return Q.Store(tmp_path / "q", tmp_path, CONF)


def test_a_training_run_finishes_and_the_hook_is_called(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    g = Fake(store, tmp_path, _train(tmp_path, 599_916_544))
    assert g.turn()
    job = store.job("t")
    assert (job["status"], job["done"], job["units"]) == ("done", 600, 600)
    assert job["policy"] == "runs/ppo-v2/best.npz"
    assert [j["policy"] for j in g.hooked] == [job["policy"]]
    sets = _sets(g.ran[0])
    assert sets["ppo.init"] == G.wsl_path(tmp_path / "runs" / "old" / "best.npz")
    assert sets["out.root"] == G.wsl_path(tmp_path / "runs")
    assert "TBOI_REV=abc1234" in g.ran[0]
    assert b"\r" not in (store.home / "gpu" / "t.sh").read_bytes()
    assert not g.turn() and len(g.hooked) == 1


def test_a_crash_goes_on_as_a_new_run_with_the_rest_of_the_steps(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    g = Fake(store, tmp_path, _train(tmp_path, 406_000_000, done=False),
             _train(tmp_path, 194_000_000))
    g.turn()
    job = store.job("t")
    assert job["status"] == "queued" and "goes on as ppo-v2b" in job["reason"]
    g.turn()
    words = g.ran[1]
    sets = _sets(words)
    assert words[words.index("--name") + 1] == "ppo-v2b"
    assert sets["ppo.total_steps"] == "194000000"
    assert float(sets["ppo.lr"]) == pytest.approx(1e-4 * 194 / 600, rel=0.01)
    assert sets["ppo.init"] == G.wsl_path(tmp_path / "runs" / "ppo-v2" / "policy.npz")
    job = store.job("t")
    assert (job["status"], job["done"], job["policy"]) == ("done", 600,
                                                           "runs/ppo-v2b/best.npz")


def test_it_gives_up_without_progress(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    g = Fake(store, tmp_path, *[_train(tmp_path, 0, done=False)] * 2)
    while g.turn():
        pass
    job = store.job("t")
    assert job["status"] == "failed" and "without getting anywhere" in job["reason"]
    assert len(g.ran) == 2 and not g.hooked


def test_at_most_two_continuations(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    g = Fake(store, tmp_path, *[_train(tmp_path, 100_000_000, done=False)] * 3)
    while g.turn():
        pass
    job = store.job("t")
    assert job["status"] == "failed" and len(g.ran) == 3 and job["done"] == 300


def test_recover_watches_a_live_run_instead_of_starting_another(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    first = Fake(store, tmp_path, lambda words: None)
    first.follow = lambda job, proc: None              # the runner dies here
    first.turn()
    _train(tmp_path, 599_916_544, done=False)(first.ran[0])
    store.give()                                       # paused doesn't matter: nothing starts

    g = Fake(store, tmp_path)
    g.there = [True, True, True]
    g.recover()
    real = g.progress

    def progress(job, segment):                        # it finishes while being watched
        real(job, segment)
        if not g.there:
            (tmp_path / "runs" / "ppo-v2" / "summary.md").write_text("x")
    g.progress = progress
    assert g.turn()
    assert not g.ran and store.job("t")["status"] == "done" and len(g.hooked) == 1
    assert r"[t]rain\.ppo --name ppo-v2( |$)" in g.asked[0]


def test_unapproved_and_small_batches_wait(store, tmp_path):
    _add(store, "a", "train", 1, recipe={k: v for k, v in _recipe().items() if k != "approved"})
    _add(store, "b", "train", 2, recipe=_recipe(name="ppo-v3", changes=CHANGES[:1]))
    g = Fake(store, tmp_path)
    assert not g.turn() and not g.ran
    blocked = Q.read_json(store.home / "runner-gpu.json")["blocked"]
    assert "not approved" in blocked["a"] and "1 of 3 changes" in blocked["b"]


def test_due(tmp_path):
    old = [{"what": "x", "since": (TODAY - dt.timedelta(days=3)).isoformat()}]
    assert G.due(_recipe(changes=old), G.BATCH, TODAY, tmp_path) == ""
    (tmp_path / "runs" / "ppo-v2").mkdir(parents=True)
    assert "exists" in G.due(_recipe(), G.BATCH, TODAY, tmp_path)


def test_the_shipped_recipes_are_usable_and_empty(tmp_path):
    assert G.recipes()["recipe"] == {}
    path = tmp_path / "r.toml"
    path.write_text('[[recipe]]\nid="a"\nname="n"\napproved=2026-12-30\n'
                    'changes=[{what="w", since=2026-12-28}]\n')
    json.dumps(G.recipes(path))                        # goes into a job file
    path.write_text('[[recipe]]\nid="a"\nname="n"\nchanges=[]\nset=["ppo.init=x"]\n')
    with pytest.raises(ValueError, match="can't `set`"):
        G.recipes(path)


@pytest.mark.parametrize("per_run,clear,call", [
    ([6.0, 6.2], [0.80, 0.82], "unclear"),             # within both margins
    ([5.9, 6.2], [0.80, 0.80], "worse"),
    ([6.2, 6.2], [0.76, 0.80], "worse"),
    ([7.0, 6.2], [0.90, 0.80], "unclear"),             # never "better"
])
def test_sim_verdict(store, tmp_path, per_run, clear, call):
    _add(store, "s", "sim", policy="runs/new/best.npz", versus=["runs/old/best.npz"],
         margin={"rooms_cleared": 0.25, "clear_rate": 0.03})
    g = Fake(store, tmp_path, _sim(clear, per_run))
    assert g.turn()
    assert store.job("s")["status"] == "done"
    v = store.verdicts("s")["sim"]
    assert v["call"] == call and "than old" in v["text"] and v["lines"] == []
    assert len(list((tmp_path / "eval" / "sim_evals").rglob("*.json"))) == 2
    script = (store.home / "gpu" / "s.sh").read_text()
    assert "XLA_PYTHON_CLIENT_PREALLOCATE=false" in script and "--sequence 8" in script


def test_a_sim_job_waits_for_its_training_and_takes_the_continued_run(store, tmp_path):
    _add(store, "t", "train", 1, recipe=_recipe())
    _add(store, "s", "sim", 2, after="t", policy="runs/ppo-v2/best.npz",
         versus=["runs/old/best.npz"])
    g = Fake(store, tmp_path, _train(tmp_path, 406_000_000, done=False),
             _train(tmp_path, 194_000_000), _sim([0.8, 0.8], [6, 6]))
    while g.turn():
        pass
    assert store.job("s")["status"] == "done"
    assert any(w.endswith("ppo-v2b/best.npz") for w in g.ran[2])


def test_paused_starts_nothing(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    store.give()
    g = Fake(store, tmp_path)
    assert not g.turn() and not g.ran
    assert Q.read_json(store.home / "runner-gpu.json")["state"] == "paused"


def test_a_failing_hook_is_said_once(store, tmp_path):
    _add(store, "t", "train", recipe=_recipe())
    g = Fake(store, tmp_path, _train(tmp_path, 599_916_544))

    def boom(job):
        raise ValueError("no")
    g.on_trained = boom
    g.turn()
    assert "queueing its checks failed" in g.needs_you and not g.turn()
