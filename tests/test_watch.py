"""The overseer's watch (eval/watch.py): what is news, and that it's told once."""

import json
import os
import time

import pytest

from eval import evalq as Q
from eval import watch as W
from tests.test_evalq import CONF


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A store with one running job, a live runner and a clock to turn."""
    store, clock = Q.Store(tmp_path / "q", tmp_path, CONF), Clock()
    monkeypatch.setattr(Q.time, "time", clock)
    job(store, "a", status="running", done=3)
    runner(store, clock)
    w = W.Watch(store, clock)
    assert tell(w) == []                       # the first look only learns what there is
    return store, clock, w


def job(store, jid, order=0, **state):
    Q.write_json(store.home / "jobs" / f"{jid}.json",
                 {"id": jid, "order": order, "hold": False, "units": 12, "protocol": "smoke"})
    Q.write_json(store.home / "state" / f"{jid}.json", state)


def runner(store, clock, state="playing", needs_you=""):
    Q.write_json(Q.runner_file(store.home, 1),
                 {"time": clock.t, "state": state, "needs_you": needs_you})


def tell(w):
    news, state = w.look()
    w.remember(state)
    return news


def later(store, clock, w, seconds, step=W.POLL_S, **kw):
    """Let time pass as the real loop does; all news on the way."""
    out = []
    for _ in range(int(seconds / step)):
        clock.t += step
        runner(store, clock, **kw)
        out += tell(w)
    return out


def test_a_finished_job_is_told_once_with_its_verdict_even_between_two_watches(world):
    store, clock, w = world
    Q.write_json(store.home / "verdicts" / "a.json", {"old": {"text": "Better."}})
    job(store, "a", status="done", done=12)
    job(store, "b", 1, status="running", done=0)
    w = W.Watch(store, clock)                  # another session, later
    assert tell(w) == ["a: done, 12/12", "  against old: Better."]
    assert tell(w) == [] and tell(W.Watch(store, clock)) == []
    Q.write_json(store.home / "verdicts" / "a.json",
                 {"old": {"text": "Better."}, "ref": {"text": "Level."}})
    assert tell(w) == ["a: a new verdict", "  against ref: Level."]


def test_a_problem_has_to_last_and_is_told_again_only_after_it_was_over(world):
    store, clock, w = world
    stuck = {"needs_you": "The game is stuck."}
    assert later(store, clock, w, 60, **stuck) == []
    assert later(store, clock, w, 60) == []
    news = later(store, clock, w, 600, **stuck)
    assert news == ["NEEDS A LOOK: Game 1: The game is stuck."]
    w = W.Watch(store, clock)
    assert later(store, clock, w, 600, **stuck) == []
    later(store, clock, w, 60)
    assert len(later(store, clock, w, 600, **stuck)) == 1


def test_a_dead_runner_is_news_but_not_while_the_user_has_the_game(world):
    store, clock, w = world
    store.give()
    assert later(store, clock, w, 600, state="stopped") == []
    store.resume()
    news = later(store, clock, w, 600, state="stopped")
    assert len(news) == 1 and "runner isn't running" in news[0]


def test_an_empty_queue_is_news(world):
    store, clock, w = world
    job(store, "a", status="done", done=12)
    news = later(store, clock, w, 600, state="idle")
    assert news[0].startswith("a: done") and "queue is empty" in news[1] and len(news) == 2


def test_no_progress_for_long_is_news_unless_the_laptop_slept(world):
    store, clock, w = world
    clock.t += W.STALL_S * 2
    assert later(store, clock, w, W.STALL_S - 60) == []
    news = later(store, clock, w, 600)
    assert len(news) == 1 and "a has been at 3/12" in news[0]


def write_run(d, t, steps=50e6, summary=False):
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text(json.dumps({"ppo": {"total_steps": 100e6}}))
    (d / "metrics.jsonl").write_text(json.dumps({"steps": steps}) + "\n" + '{"cut')
    os.utime(d / "config.json", (t - 60, t - 60))
    os.utime(d / "metrics.jsonl", (t, t))
    if summary:
        (d / "summary.md").write_text("x")
        os.utime(d / "summary.md", (t, t))


def test_training_that_ends_or_crashes_is_news_in_a_worktree_too(world):
    store, clock, w = world
    good = store.root / "runs" / "good"
    bad = store.root / ".claude" / "worktrees" / "x" / "runs" / "bad"
    write_run(bad, clock.t)
    for _ in range(3):
        write_run(good, clock.t)
        assert later(store, clock, w, 300) == []
    news = later(store, clock, w, 600)
    write_run(good, clock.t, 100e6, summary=True)
    news += later(store, clock, w, 60)
    assert "bad STOPPED at 50M of 100M" in news[0]
    assert "runs/good finished at 100M of 100M" in news[1] and len(news) == 2


def test_old_unfinished_runs_are_not_news(tmp_path):
    clock = Clock()
    store = Q.Store(tmp_path / "q", tmp_path, CONF)
    write_run(tmp_path / "runs" / "old", clock.t - 1e6)
    w = W.Watch(store, clock)
    assert tell(w) == [] and tell(w) == []
