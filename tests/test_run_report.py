"""eval/run_report.py on hand-built raw logs."""

import gzip
import json

import numpy as np
import pytest

from eval import run_report as rr

FLY, SHOOTER_202, BOSS = (13, 0), (202, 0), (20, 0)


class Log:
    """Builds a session's raw log step by step."""

    def __init__(self):
        self.recs, self.frame = [], 0

    def event(self, name, **kw):
        self.recs.append({"dir": "in", "wall": 0, "msg": {"t": "event", "name": name, **kw}})

    def start(self, seed):
        self.frame = 0
        self.event("game_started", continued=False, seed=seed)

    def step(self, mode="combat", n=1, room=1, stage=1, rtype=1, clear=False, npcs=(), hp=6,
             plate=None, human=False, takeover=False, pickups=(), dbg=None):
        for i in range(n):
            self.frame += 2
            r = {"list_idx": room, "stage": stage, "type": rtype, "clear": clear, "shape": 1}
            if plate is not None and i == 0:     # the grid is only sent when it changes
                r["grid"] = {"types": "0,20,15", "states": f"0,{plate},0", "colls": "0,0,0"}
            self.recs.append({"dir": "in", "wall": 0, "msg": {
                "t": "obs", "frame": self.frame, "mode": "record" if human else "control",
                "player": {"x": 300, "y": 300, "hearts": hp, "soul": 0}, "room": r,
                "npcs": list(npcs), "projectiles": [], "pickups": list(pickups)}})
            self.recs.append({"dir": "out", "wall": 0, "msg": {
                "t": "act", "frame": self.frame, "move": 0, "shoot": 0, "takeover": takeover,
                "dbg": dbg or {"mode": mode}}})

    def hit(self, source=FLY, amount=1.0, flags=0):
        self.event("damage", source_type=source[0], source_variant=source[1], flags=flags,
                   amount=amount, tier="low")

    def write(self, root, ts, rows, tail=""):
        session, results = root / "data" / ts, root / "results" / f"{ts}-bot"
        session.mkdir(parents=True)
        results.mkdir(parents=True)
        with gzip.open(session / "raw.jsonl.gz", "wt", encoding="utf-8") as f:
            f.write("".join(json.dumps(r) + "\n" for r in self.recs) + tail)
        (results / "results.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        return results, session


def _npc(kind, vuln=True, **kw):
    return {"type": kind[0], "var": kind[1], "x": 320, "y": 300, "vx": 0, "vy": 0, "size": 13,
            "active": True, "vuln": vuln, "coll": 4, "max_hp": 10, **kw}


def _row(seed, outcome="death", stage=1, **kw):
    return {"seed": seed, "outcome": outcome, "stage_reached": stage, "low_level": "bot", **kw}


TURRET = _npc(SHOOTER_202, vuln=False)


def _areas_log():
    log = Log()
    log.start("SKIP 0000")                                   # restarted out of: never played
    log.step(dbg={"eval": "restarting"}, n=2)
    log.start("AAAA AAAA")
    log.step("combat", room=1, npcs=[_npc(FLY)])
    log.hit()                                                # normal
    log.step("approach", room=1, npcs=[_npc(FLY)])
    log.hit()                                                # approach
    log.step("navigate", room=1, clear=True)
    log.hit((0, 8), 2.0, flags=1 << 7)                       # cleared: plain spikes
    log.step("blocked", room=1, clear=True)
    log.hit()                                                # cleared, although `blocked`
    log.step("combat", room=2, npcs=[TURRET, _npc(FLY)], plate=0)
    log.hit()                                                # normal: the fly can be hurt
    log.step("stuck", room=2, npcs=[TURRET], n=3)
    log.hit()                                                # plate, although `stuck`
    log.step("puzzle", room=2)
    log.hit((0, 9), 2.0, flags=1 << 7)                       # puzzle: on/off spikes
    log.step("combat", room=2, npcs=[TURRET], plate=3)
    log.hit()                                                # normal: the plate is pressed
    log.step("combat", room=3, rtype=5, hp=3, npcs=[_npc(BOSS, boss=True, max_hp=250)])
    log.hit(BOSS)                                            # boss, and the last hit
    log.event("game_end", gameover=True)
    log.step(dbg={"eval": "restarting"})
    log.hit()                                                # nobody is playing
    return log


def test_each_hit_goes_to_the_first_area_that_fits(tmp_path):
    _, session = _areas_log().write(tmp_path, "20260101-000000", [])
    runs = rr.walk_session(session, workers=1)
    assert [r.seed for r in runs] == ["AAAA AAAA"]
    r = runs[0]
    assert [h.area for h in r.hits] == ["normal", "approach", "cleared", "cleared", "normal",
                                       "plate", "puzzle", "normal", "boss"]
    assert [h.cause for h in r.hits][:3] == ["contact", "contact", "spikes"]
    assert r.steps == sum(r.modes.values()) == sum(r.areas.values()) == 11
    assert r.areas["plate"] == 3 and r.visits[1].plate_steps == 3
    assert [(v.room, v.type) for v in r.visits] == [(1, 1), (2, 1), (3, 5)]
    assert r.visits[2].boss.startswith("monstro") or r.visits[2].boss == "20/0"
    assert r.visits[0].clear_out and not r.visits[2].clear_out and r.visits[2].hp_in == 3


def test_steps_and_hits_of_a_human_are_left_out(tmp_path):
    log = Log()
    log.start("AAAA AAAA")
    log.step(n=2)
    log.step(human=True, n=5)
    log.hit()
    log.step(takeover=True, n=3)
    log.hit()
    log.step()
    log.hit()
    log.hit(flags=1 << 21)                                   # fake damage isn't a hit
    _, session = log.write(tmp_path, "20260101-000000", [])
    (r,) = rr.walk_session(session, workers=1)
    assert r.steps == 3 and len(r.hits) == 1


def test_parallel_walk_cache_and_a_cut_off_log(tmp_path):
    log = _areas_log()
    log.start("BBBB BBBB")
    log.step(n=2)
    _, session = log.write(tmp_path, "20260101-000000", [], tail='{"dir": "in", "ms')
    runs = rr.walk_session(session, workers=2)
    assert [r.seed for r in runs] == ["AAAA AAAA", "BBBB BBBB"]
    cache = session / rr.CACHE
    assert cache.exists() and rr.walk_session(session, workers=1) == runs    # from the cache
    cache.unlink()
    assert rr.walk_session(session, workers=1) == runs                       # and afresh


def _group(tmp_path, monkeypatch, log, rows, ts="20260101-000000"):
    results, session = log.write(tmp_path, ts, rows)
    monkeypatch.setattr(rr, "find_session", lambda d: session)
    return results, rr.load_group([results], workers=1)


def test_report_numbers(tmp_path, monkeypatch):
    log = _areas_log()
    log.start("BBBB BBBB")
    log.step("cleanup", clear=True, n=80, pickups=[{"var": 20, "sub": 6, "x": 310, "y": 300}])
    log.step("combat", room=2, stage=2, hp=9, npcs=[_npc(FLY)], n=4)
    log.start("CCCC CCCC")                                   # still playing: no results row
    log.step()
    rows = [_row("AAAA AAAA"), _row("bbbbbbbb", "stuck", 2), _row("LOST LOST")]
    _, g = _group(tmp_path, monkeypatch, log, rows)
    assert [r.outcome for r in g.runs] == ["death", "stuck"] and g.missing == ["LOST LOST"]
    text = rr.report(g)
    assert "9 hits, 11 half hearts" in text and "left out:** LOST LOST" in text
    # cleared 3 + approach 1 + plate 1 + puzzle 2 of 11; the last hit was the boss's
    assert "7 of 11 half hearts (64%) and the last hit in 0 of 1 deaths" in text
    values = {(m.task, m.name): rr.ratio(*rr._values(m, g.runs)) for m in rr.MEASURES}

    def value(start):
        (v,) = [v for (_, name), v in values.items() if name.startswith(start)]
        return v
    assert value("Hits from on/off spikes") == 1 / 5         # 5 rooms entered
    assert value("Hits in cleared rooms") == 2 / 5
    assert value("Rooms spent pushing at a sticky") == 1 / 5
    assert value("Hits per 1,000 `approach`") == 1.0
    assert value("Runs that ended stuck") == 0.5
    assert value("Damage per boss fight") == 1.0 and value("Boss fights won") == 0.0
    assert value("Boss fights entered with") == 1.0
    assert value("Health on reaching a new floor") == 9.0
    assert value("Deaths in plate rooms") == 0.0             # it died in the boss room
    assert "| 1 | BBBB BBBB | stuck | normal room, stage 2 | 4 | combat 4 |" in text


def test_compare_reports_both_groups(tmp_path, monkeypatch):
    def log(hits):
        out = Log()
        for i in range(8):
            out.start(f"RUN{i} AAAA")
            out.step("approach", n=10, npcs=[_npc(FLY)])
            for _ in range(hits):
                out.hit()
        return out
    rows = [_row(f"RUN{i} AAAA") for i in range(8)]
    _, a = _group(tmp_path, monkeypatch, log(3), rows, "20260101-000000")
    _, b = _group(tmp_path, monkeypatch, log(1), rows, "20260102-000000")
    text = rr.report(a, b)
    line = next(x for x in text.splitlines() if "`approach` steps" in x)
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells[2:6] == ["300.00", "100.00", "24 / 80", "8 / 80"] and float(cells[6]) < 0.01


def test_whole_runs_are_shuffled_not_hits():
    # One awful run in ten explains the whole difference: not evidence, however many hits.
    a = np.array([0.0] * 9 + [50.0]), np.ones(10)
    b = np.zeros(10), np.ones(10)
    assert rr.ratio_perm_p(a, b) > 0.9
    assert rr.ratio_perm_p((np.full(10, 5.0), np.ones(10)), b) < 0.001
    nothing = np.zeros(3), np.zeros(3)                       # e.g. no plate room on either side
    assert rr.ratio_perm_p(nothing, nothing) == 1.0


def test_room_suites_are_refused(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="eval.triage"):
        _group(tmp_path, monkeypatch, _areas_log(), [_row("AAAA AAAA", challenge="r001")])
