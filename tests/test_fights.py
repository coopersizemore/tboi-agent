"""eval/fights.py: what fights are made of, from raw observations."""

import json

import pytest

from bridge import schema as S
from eval import fights as F


def npc(x, y=0.0, vx=0.0, **kw):
    return {"x": x, "y": y, "vx": vx, "vy": 0.0, "type": 10, "var": 0, "size": 13.0, "age": 50,
            "max_hp": 10.0, "active": True, "vuln": True, "boss": False, "coll": 4, "state": 4} | kw


def shot(x, vx, **kw):
    return {"x": x, "y": 0.0, "vx": vx, "vy": 0.0, "flags": 0} | kw


def obs(frame, npcs, shots=(), clear=False, room=1, kind=1):
    return {"frame": frame, "npcs": list(npcs), "projectiles": list(shots),
            "player": {"x": 0.0, "y": 0.0, "damage": 4.0, "max_fire_delay": 10.0},
            "room": {"stage": 1, "list_idx": room, "type": kind, "clear": clear}}


def record(*steps, outcome=""):
    rec = F.Recorder()
    for s in steps:
        rec.hit(*s) if isinstance(s, tuple) else rec.obs(s)
    rec.close(outcome)
    return rec.fights


def walk(n, start=0, **kw):
    """An enemy standing at 300 for `n` observations, two updates apart."""
    return [obs(start + 2 * i, [npc(300.0, age=50 + 2 * i)], **kw) for i in range(n)]


def test_a_fight_ends_with_the_room_and_very_short_ones_are_dropped():
    a = record(*walk(6), obs(12, [], clear=True), *walk(2, 20, room=2), *walk(5, 30, room=3))
    assert [f["steps"] for f in a] == [6, 5]
    assert [len(f["tracks"]) for f in a] == [1, 1]


def test_a_shot_counts_once_with_its_warning():
    steps = []
    for i in range(12):
        n = npc(300.0, age=50 + 2 * i, state=8 if 3 <= i < 8 else 4)
        s = [shot(280.0 - 16 * (i - 8), -8.0)] if i >= 8 else []
        steps.append(obs(2 * i, [n], s))
    f, = record(*steps)
    assert [(s["speed"], s["warning"], s["by"]) for s in f["shots"]] == [(8.0, 10, 0)]
    assert [v[1] for v in f["tracks"][0]["volleys"]] == [1]


def test_a_shot_without_an_attack_state_has_no_warning():
    f, = record(*walk(4), obs(8, [npc(300.0, age=58)], [shot(290.0, -12.0),
                                                       shot(290.0, 12.0, flags=F.HARMLESS)]))
    assert [s["warning"] for s in f["shots"]] == [0]
    m = F.measure([f])
    assert m["no_warning"] == 1.0 and m["shots_over_10"] == 1.0 and m["exploding_shots"] == 0.0


def test_exploding_shots_are_counted():
    boom = S.PROJ_EXPLODES & -S.PROJ_EXPLODES
    f, = record(*walk(4), obs(8, [npc(300.0, age=58)], [shot(290.0, -5.0, flags=boom)]))
    assert F.measure([f])["exploding_shots"] == 1.0


def test_contact_goes_to_the_nearest_of_that_kind_with_its_speed_and_age():
    steps = [obs(2 * i, [npc(300.0, age=50 + 2 * i)]) for i in range(20)]
    for i in range(20, 25):                                    # one that turns up late, dashing
        steps.append(obs(2 * i, [npc(300.0, age=50 + 2 * i),
                                 npc(120.0 - 28 * (i - 20), vx=-14.0, age=2 * (i - 20))]))
    f, = record(*steps, ("contact", (10, 0)))
    assert len(f["tracks"]) == 2
    h, = f["hits"]
    assert (h["speed"], h["late"], h["by_boss"]) == (14.0, True, False)
    m = F.measure([f])
    assert m["contact_over_13"] == 1.0 and m["contact_late"] == 1.0 and m["late_enemies"] == 0.5


def test_the_sim_names_the_culprit_by_slot():
    steps = [obs(2 * i, [npc(20.0, age=50 + 2 * i, sub=0),
                         npc(40.0, vx=7.0, age=50 + 2 * i, sub=3)]) for i in range(5)]
    f, = record(*steps, ("contact", None, 3))
    assert f["hits"][0]["speed"] == 7.0


def test_dashes_are_stretches_on_the_ground():
    t = {"speed": [1, 7, 15, 9, 2, 20, 8], "solid": [True] * 5 + [False, True]}
    assert F.dashes(t) == [(15, 3), (8, 1)]


def test_toughness_and_the_split_by_room():
    boss = [obs(2 * i, [npc(300.0, age=50 + 2 * i, boss=True, max_hp=250.0),
                        npc(200.0, age=50 + 2 * i, type=12, vuln=False, max_hp=99.0)], kind=5)
            for i in range(5)]
    s = F.summary(record(*boss, obs(10, [], clear=True), *walk(5, 20, room=2)))
    assert s["boss"]["fights"] == s["normal"]["fights"] == 1
    assert s["boss"]["tears_boss"] == [63, 63, 63]             # 250 / 4 damage, rounded up
    assert s["boss"]["tears_room"][1] == 63                    # what can't be hurt isn't counted
    assert s["normal"]["tears_boss"] is None


def test_compare_prints_both_sides(tmp_path, capsys):
    a = F.summary(record(*walk(5)))
    paths = []
    for name in ("logged", "sim"):
        paths.append(tmp_path / f"{name}.json")
        paths[-1].write_text(json.dumps(a | {"rooms": 1}), encoding="utf-8")
    F.main(["--compare", *map(str, paths)])
    out = capsys.readouterr().out
    assert "| measure | logged | sim |" in out and "| tears_room | 3 / 3 / 3 | 3 / 3 / 3 |" in out
    with pytest.raises(SystemExit):
        F.main([])


def test_late_enemies_are_told_apart_and_companions_and_boss_shots_counted():
    old = lambda i, x, **kw: npc(x, age=50 + 2 * i, **kw)  # noqa: E731
    boss = lambda i: old(i, 300.0, boss=True, type=20)  # noqa: E731
    steps = [obs(2 * i, [boss(i), old(i, 100.0), old(i, -200.0)]) for i in range(20)]
    # The one at 100 dies and two turn up there; another appears beside the one at -200.
    kids = [npc(90.0, type=18), npc(110.0, type=18)]
    for i in range(20, 30):
        young = [k | {"age": 2 * (i - 20)} for k in kids]
        born = [npc(-240.0, type=85, age=2 * (i - 20))]
        steps.append(obs(2 * i, [boss(i), old(i, -200.0), *young, *born],
                         [shot(290.0 - 16 * (i - 28), -8.0, spawner=20)] if i >= 28 else []))
    f, = record(*steps)
    assert [F.origin(f, i) for i in range(6)] == [None, None, None, "death", "death", "living"]
    m = F.measure([f])
    assert m["beside_boss_mean"] == 2.0 and m["beside_boss_none"] == 0.0
    assert m["late_from_death"] == pytest.approx(2 / 6, abs=1e-3)
    assert m["boss_shot_speed"] == [8.0, 8.0, 8.0] and m["other_shot_speed"] is None
