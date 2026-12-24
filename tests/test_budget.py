"""eval/budget.py: each part of the bot on its own line, and same-seed comparisons."""

import json

import numpy as np
import pytest

from eval import budget as B
from eval import run_report as rr
from tests.test_run_report import FLY, Log, _npc, _row

FAR = {**_npc(FLY), "x": 500}


def _run(seed, fights=4, lost=1.0, stage=1, outside=0.0, gained=0, reached=1):
    """A run with `fights` normal fights on `stage`, each costing `lost` half hearts."""
    r = rr.RunLog(seed, stage=reached, outcome="death")
    for i in range(fights):
        r.visits.append(rr.Visit(stage, i, 1, False, 6, fought=True, fight_steps=10))
        if lost:
            r.hits.append(rr.RunHit(i, stage, "combat", "normal", "contact", "fly", lost))
    if outside:
        r.hits.append(rr.RunHit(0, stage, "navigate", "cleared", "spikes", "spikes", outside))
    r.gained[stage] = gained
    return r


def test_walk_records_health_gained_and_close_steps(tmp_path):
    log = Log()
    log.start("AAAA AAAA")
    log.step(npcs=[_npc(FLY)], n=3, hp=3)            # 20 units away
    log.step(npcs=[FAR], hp=2)
    log.step("navigate", clear=True, hp=4)           # picked up a heart
    log.step("navigate", clear=True, hp=4, stage=2)
    log.step("navigate", clear=True, hp=5, stage=2)
    results, session = log.write(tmp_path, "20260101-000000", [_row("AAAA AAAA", stage=2)])
    run = rr.load_group([results], [session]).runs[0]
    assert run.gained == {1: 2, 2: 1}
    assert (run.visits[0].fight_steps, run.visits[0].near_steps) == (4, 3)
    again = rr.RunLog.from_json(json.loads(json.dumps(run.to_json())))
    assert again.gained == run.gained
    m = B.measure([run])
    assert m.row("gained").cand == 1.5 and m.row("near_low").cand == 75.0


def test_fight_line_ignores_how_far_a_run_got():
    # Both lose 0.2 per fight on stage 1 and 1.0 on stage 5; one gets there more often.
    early = [_run("A", 8, 0.2, 1), _run("B", 2, 1.0, 5)]
    late = [_run("A", 2, 0.2, 1), _run("B", 8, 1.0, 5)]
    a, b = B.measure(early).row("fight").cand, B.measure(late).row("fight").cand
    assert a == pytest.approx(b)
    w = B.MIX[[0, 4]] / B.MIX[[0, 4]].sum()
    assert a == pytest.approx(w @ [0.2, 1.0])


def test_each_loss_goes_to_its_own_line():
    base = [_run(f"S{i}", lost=0.5) for i in range(30)]
    cand = [_run(f"T{i}", lost=0.5, outside=1.0) for i in range(30)]     # no shared seeds
    b = B.compare(base, cand)
    assert b.pairs == 0 and b.n_base == b.n_cand == 30
    assert b.row("fight").diff == 0 and b.row("fight").p == 1.0
    out = b.row("outside")
    assert out.diff == pytest.approx(2.5) and out.p < 0.01 and out.lo > 0


def test_same_seeds_are_paired_and_that_finds_smaller_differences():
    rng = np.random.default_rng(0)
    luck = rng.integers(1, 9, 30)                    # how far a seed lets anyone get
    base = [_run(f"AB {i:02d}", reached=int(s)) for i, s in enumerate(luck)]
    cand = [_run(f"ab{i:02d}", reached=int(s) + (i % 2)) for i, s in enumerate(luck)]
    paired = B.compare(base, cand[::-1])             # order doesn't matter, nor spelling
    assert paired.pairs == 30
    for r in cand:
        r.seed = "X" + r.seed
    alone = B.compare(base, cand)
    assert alone.pairs == 0
    assert paired.row("stage").diff == pytest.approx(alone.row("stage").diff) == 0.5
    assert paired.row("stage").p < 0.01 < 0.2 < alone.row("stage").p


def test_no_difference_is_rarely_significant():
    rng = np.random.default_rng(1)
    low = 0
    for k in range(60):
        g = [[_run(f"{i}", lost=float(rng.poisson(1)), reached=int(rng.integers(1, 7)))
              for i in range(20)] for _ in range(2)]
        low += B.compare(*g, n=400, seed=k).row("fight").p < 0.05
    assert low <= 8


def test_table_and_json():
    b = B.compare([_run("A")] * 3, [_run("B")] * 3)
    text = "\n".join(B.table(b))
    assert "3 runs against 3, different seeds" in text and "fixed stage mix" in text
    boss = next(r for r in b.to_json()["rows"] if r["key"] == "boss")
    assert boss["base"] is None and boss["p"] is None        # no boss fight anywhere
