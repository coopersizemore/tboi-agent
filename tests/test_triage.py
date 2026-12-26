"""eval/triage.py on hand-built raw logs."""

import gzip
import json
from collections import Counter

from eval import triage


def _write(session, records):
    session.mkdir(parents=True)
    with gzip.open(session / "raw.jsonl.gz", "wt", encoding="utf-8") as f:
        for direction, msg in records:
            f.write(json.dumps({"dir": direction, "wall": 0, "msg": msg}) + "\n")


def _npc(t, v, x, y, vx=0.0, vy=0.0, **kw):
    return {"type": t, "var": v, "x": x, "y": y, "vx": vx, "vy": vy, "size": 13,
            "active": True, "vuln": True, "coll": 4, **kw}


def _obs(frame, npcs, projectiles=(), mode="control", idx=-3, variant=500, shape=1):
    return ("in", {"t": "obs", "frame": frame, "mode": mode,
                   "player": {"x": 300, "y": 300},
                   "room": {"idx": idx, "variant": variant, "type": 1, "shape": shape},
                   "npcs": list(npcs), "projectiles": list(projectiles)})


def _ev(name, **kw):
    return ("in", {"t": "event", "name": name, **kw})


SHOOTER, CHASER, POKY = (12, 0), (10, 0), (44, 0)


def _session(tmp_path):
    """One challenge: a moving shooter (type 12) that shoots, a chaser (type 10) and an
    invulnerable slider (Poky). Hits: a shot from the shooter, chaser contact, a Poky
    contact, one human (takeover) hit, and creep."""
    recs = [_ev("game_started", continued=False, seed="AAAA BBBB")]
    recs.append(_obs(0, [], idx=84))                     # the start room: not the challenge
    for f in range(1, 21):
        shot = {"x": 290, "y": 300, "size": 5, "flags": 0, "spawner": 12, "fall_accel": 0}
        npcs = [_npc(*SHOOTER, 100 + f, 100, vx=1.5),
                _npc(*CHASER, 200, 200 + f, vy=2.0),
                _npc(*POKY, 400, 100, vx=3.0, vuln=False, invinc=True)]
        recs.append(_obs(2 * f, npcs, [shot]))
        recs.append(("out", {"t": "act", "frame": 2 * f, "move": 0, "shoot": 0}))
        if f == 5:
            recs.append(_ev("damage", source_type=9, source_variant=0, flags=0, tier="low"))
        if f == 8:
            recs.append(_ev("damage", source_type=10, source_variant=0, flags=0, tier="low"))
        if f == 9:
            recs.append(_ev("damage", source_type=44, source_variant=0, flags=0, tier="low"))
        if f == 10:
            recs.append(_ev("damage", source_type=10, source_variant=0, flags=0, tier="human"))
        if f == 12:
            recs.append(_ev("damage", source_type=1000, source_variant=22, flags=1 << 4,
                            tier="low"))
    recs.append(_ev("game_end", gameover=True))
    path = tmp_path / "data" / "eval" / "20261220-100000"
    _write(path, recs)
    return path


def test_profiles_and_hit_classification(tmp_path):
    attempts, profiles = triage.walk_session(_session(tmp_path))
    assert len(attempts) == 1 and attempts[0].seed == "AAAA BBBB" and attempts[0].variant == 500
    st = profiles["12.0"].stats()
    assert st["moves"] and st["shoots"] and not profiles["10.0"].stats()["shoots"]
    assert profiles["44.0"].stats()["invulnerable"]
    hits = attempts[0].hits
    assert len(hits) == 4                                   # the human's hit is left out
    shot, chaser, poky, creep = hits
    assert shot.source == "12.0" and shot.status == "modeled" and shot.mechanic == "straight shot"
    assert chaser.status == "modeled" and chaser.mechanic == "chaser" and chaser.enemy
    assert poky.status == "modeled" and poky.mechanic == "guarded enemy"     # sim v1.3 guards
    assert creep.status == "modeled" and creep.mechanic == "creep" and not creep.enemy   # v1.5


def test_buckets_use_demo_coverage_only_for_modeled_enemies(tmp_path):
    attempts, _ = triage.walk_session(_session(tmp_path))
    shot, chaser, _, creep = attempts[0].hits
    assert triage.bucket(shot, Counter()) == "demo-coverage"      # sim v1.6 armed movers
    assert triage.bucket(creep, Counter()) == "policy"            # modeled, not an enemy
    assert triage.bucket(chaser, Counter({"10.0": 10})) == "demo-coverage"
    assert triage.bucket(chaser, Counter({"10.0": 5000})) == "policy"
    assert chaser.demo_steps == 5000


def test_session_cover_counts_human_and_takeover_steps_only(tmp_path):
    recs = [_obs(0, [_npc(*CHASER, 1, 1)], mode="record"),
            _obs(2, [_npc(*CHASER, 1, 1)]),                          # the agent: not counted
            ("out", {"t": "act", "frame": 2, "move": 0, "shoot": 0}),
            _obs(4, [_npc(*CHASER, 1, 1), _npc(*SHOOTER, 1, 1)]),   # a takeover step
            ("out", {"t": "act", "frame": 4, "move": 1, "shoot": 0, "takeover": True})]
    s = tmp_path / "demo"
    _write(s, recs)
    c = triage.session_cover(s)
    assert c["10.0"] == 2 and c["12.0"] == 1 and c["10.*"] == 2
    assert (s / triage.COVER_CACHE).exists()
    assert triage.session_cover(s) == c                              # from the cache


def test_full_report_and_session_lookup(tmp_path):
    session = _session(tmp_path)
    res = tmp_path / "eval" / "results" / "20261220-100001-ppo-x"
    res.mkdir(parents=True)
    row = {"challenge": "r001", "outcome": "death", "boss": False, "goto": "d.500",
           "run_seed": "AAAA BBBB", "low_level": "ppo-x", "hits": {"low": 4}}
    (res / "results.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert triage.find_session(res, session.parent) == session
    early = tmp_path / "eval" / "results" / "20261220-095000"
    assert triage.find_session(early, session.parent) is None

    # A second game's session, started later but before the results: not this one's.
    other = session.parent / f"{session.name}-p8125"
    other.mkdir()
    (other / "raw.jsonl.gz").touch()
    assert triage.find_session(res, session.parent) == session
    assert triage.find_session(res.with_name(f"{res.name[:15]}-p8125-ppo-x"),
                               session.parent) == other
    assert triage.find_session(res.with_name(f"{res.name[:15]}-p8126"), session.parent) is None

    # Many lookups with one listing: the same answers, and the folder isn't read again.
    listed = triage.list_sessions(session.parent)
    gone = tmp_path / "not-there"
    assert triage.find_session(res, gone, listed=listed) == session
    assert triage.find_session(early, gone, listed=listed) is None
    assert triage.find_session(res, session.parent, listed=[]) is None

    t = triage.triage([res], [session], [])
    assert [h.challenge for h in t["hits"]] == ["r001"] * 4
    assert t["failures"][0]["challenge"] == "r001"
    md = triage.report_markdown(t)
    assert "demo-coverage" in md and "straight shot" in md and "r001" in md


def test_tear_tracker_scores_hits_misses_and_lined_up_shots():
    from eval.triage import TearTracker, aim_markdown

    enemy = {"x": 200.0, "y": 100.0, "vx": 0.0, "vy": 0.0, "size": 13, "active": True,
             "coll": 4, "vuln": True}
    shell = {"x": 100.0, "y": 300.0, "vx": 0.0, "vy": 0.0, "size": 13, "active": True,
             "coll": 4, "vuln": False}                          # can't be hurt right now
    tr = TearTracker()
    for k in range(8):
        tears = []
        if 20 * k < 100:                 # flies right into the enemy, gone once it lands
            tears.append({"x": 100.0 + 20 * k, "y": 100.0, "vx": 10.0, "vy": 0.0, "size": 7})
        tears.append({"x": 90.0 - 20 * k, "y": 100.0, "vx": -10.0, "vy": 0.0, "size": 7})
        if k < 4:                        # down through the shell
            tears.append({"x": 100.0, "y": 240.0 + 20 * k, "vx": 0.0, "vy": 10.0, "size": 7})
        tr.step(tears, [enemy, shell])
    tr.step([], [enemy, shell])
    shots = sorted(tr.done, key=lambda s: (s.on_target, s.damaging))
    assert len(shots) == 3
    miss, blocked, hit = shots
    assert not miss.on_target and not miss.lined_up
    assert blocked.on_target and not blocked.damaging and blocked.lined_up
    assert hit.on_target and hit.damaging and hit.lined_up and 2 < hit.dist < 3
    text = "\n".join(aim_markdown({"r001": shots}))
    assert "3 tears scored: **67% on target**" in text and "(33% on an enemy" in text


def test_laser_and_explosion_hits_by_damage_flag():
    last = {"room": {"type": 1, "shape": 1}, "player": {"x": 300, "y": 300},
            "lasers": [{"circle": False}], "npcs": [], "projectiles": []}
    laser = triage._hit({"source_type": 60, "source_variant": 0,
                         "flags": triage.DAMAGE_LASER}, last, {})
    assert (laser.status, laser.mechanic, laser.kind) == ("modeled", "laser", "hazard")
    ring = triage._hit({"source_type": 84, "source_variant": 0, "flags": triage.DAMAGE_LASER},
                       {**last, "lasers": [{"circle": True}]}, {})
    assert ring.status == "partial"
    fly = triage._hit({"source_type": 25, "source_variant": 0,
                       "flags": triage.DAMAGE_EXPLOSION}, last, {})
    troll = triage._hit({"source_type": 4, "source_variant": 3,
                         "flags": triage.DAMAGE_EXPLOSION}, last, {})
    ipecac = triage._hit({"source_type": 2, "source_variant": 0,
                          "flags": triage.DAMAGE_EXPLOSION}, last, {})
    assert fly.status == troll.status == "modeled"
    assert ipecac.status == "missing"
