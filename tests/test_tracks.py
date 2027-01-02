"""bridge/tracks.py and the schema v8 and v9 features the encoder builds from it."""

import numpy as np
import pytest

from agent.world import World
from bridge import schema as S
from bridge.encode import CH, Encoder
from bridge.tracks import EnemyTracks, beam_rows, nearest_axis
from tests.fixtures import COLL_NONE, G0, grid_1x1, npc, raw_obs, tile_center

EF = {n: i for i, n in enumerate(S.ENEMY_FEATURES)}
ATTACK, WALK = 8, 4


def vis(col, row, state, age, **over):
    return npc(col, row, type=39, var=0, state=state, age=age, **over)


def obs_at(frame, npcs, player=None, **over):
    return raw_obs(frame=frame, npcs=npcs, player=player or {}, **over)


def laser(x, y, angle=0.0):
    return {"x": x, "y": y, "size": 16.0, "angle": angle, "timeout": 30, "circle": False,
            "radius": 0.0, "var": 1, "ex": x + 200, "ey": y}


def test_state_time_counts_from_the_last_change():
    enc = Encoder()
    got = []
    for i, state in enumerate((WALK, WALK, WALK, ATTACK, ATTACK)):
        o, _ = enc.encode(obs_at(100 + 2 * i, [vis(3, 4, state, 50 + 2 * i)]))
        got.append(o["enemies"][0, EF["state_time"]] * S.STATE_TIME_SCALE)
    assert got == pytest.approx([0, 2, 4, 0, 2])


def test_two_equal_enemies_keep_their_own_clocks():
    """Same type and age, sorted by distance: each is matched by where it was."""
    enc = Encoder()
    enc.encode(obs_at(100, [vis(3, 4, WALK, 50), vis(12, 4, WALK, 50)]))
    enc.encode(obs_at(102, [vis(12, 4, ATTACK, 52), vis(3, 4, WALK, 52)]))
    o, _ = enc.encode(obs_at(104, [vis(3, 4, WALK, 54), vis(12, 4, ATTACK, 54)]))
    by_x = {round(float(r[EF["dx"]])): r[EF["state_time"]] * S.STATE_TIME_SCALE
            for r in o["enemies"][:2]}
    assert by_x == {-4: pytest.approx(4), 5: pytest.approx(2)}


def test_a_beam_keeps_the_line_it_had_when_the_charge_began():
    enc = Encoder()
    px, py = tile_center(7, 4)
    enc.encode(obs_at(100, [vis(3, 4, WALK, 50)]))
    enc.encode(obs_at(102, [vis(3, 4, ATTACK, 52)]))              # lined up: fires east
    o, _ = enc.encode(obs_at(104, [vis(3, 4, ATTACK, 54)], {"x": px, "y": py + 80}))
    r = o["enemies"][0]
    assert r[EF["beam_pending"]] == 1
    assert (r[EF["beam_cos"]], r[EF["beam_sin"]]) == (1, 0)
    # He is 2 tiles below the line now: the nearest point of the beam is 2 tiles up.
    assert (r[EF["beam_dx"]], r[EF["beam_dy"]]) == pytest.approx((0, -2))


def test_a_beam_is_no_longer_pending_once_it_is_out():
    enc = Encoder()
    x, y = tile_center(3, 4)
    enc.encode(obs_at(102, [vis(3, 4, ATTACK, 52)]))
    o, _ = enc.encode(obs_at(104, [vis(3, 4, ATTACK, 54)], lasers=[laser(x + 5, y)]))
    assert not o["enemies"][0, EF["beam_pending"]:].any()
    o, _ = enc.encode(obs_at(106, [vis(3, 4, ATTACK, 56)]))        # still in the attack state
    assert o["enemies"][0, EF["beam_pending"]] == 0


def test_only_the_state_that_charges_counts():
    """Monstro II's jumps (state 7) look like attacks, but only state 8 brings a beam."""
    for state, pending in ((7, 0), (8, 1)):
        t = EnemyTracks().update(obs_at(100, [{**vis(3, 4, state, 50), "type": 43}]))[0]
        assert t.beams == pending
    # ... also straight from one attack state into the other.
    tr = EnemyTracks()
    tr.update(obs_at(100, [{**vis(3, 4, 7, 50), "type": 43}]))
    t = tr.update(obs_at(102, [{**vis(3, 4, 8, 52), "type": 43}]))[0]
    assert (t.beams, t.onset) == (1, 102)


def test_a_rage_creep_fires_off_its_wall():
    x, y = G0[0] + 25, G0[1] + 120                                # on the left wall
    n = {**vis(3, 4, ATTACK, 50), "type": 241, "x": x, "y": y}
    t = EnemyTracks().update(obs_at(100, [n], {"x": x + 40, "y": y + 200}))[0]
    assert t.axis == (1.0, 0.0)


def test_beam_rows():
    # Emitter 3 tiles left, player on the line.
    assert beam_rows(-3, 0, (1.0, 0.0), 1) == pytest.approx((0, 0, 1, 0))
    # Firing away from him: the beam's nearest point is where it starts.
    assert beam_rows(-3, 0, (-1.0, 0.0), 1) == pytest.approx((-3, 0, -1, 0))
    # ... unless it also fires backward.
    assert beam_rows(-3, 0, (-1.0, 0.0), 2) == pytest.approx((0, 0, 1, 0))
    # Four ways: the vertical one is closest to a player above and a bit to the side.
    assert beam_rows(1, 5, (1.0, 0.0), 4) == pytest.approx((1, 0, 0, -1))
    assert nearest_axis(3, -3) == (1.0, 0.0) and nearest_axis(1, -3) == (0.0, -1.0)


def test_an_eye_aims_at_where_he_stood_when_the_charge_began():
    """Any direction, in inputs of its own: beam_* stays 0, as policies before v9 knew it."""
    enc = Encoder()
    eye = lambda state, age: {**vis(3, 1, state, age), "type": 60}  # noqa: E731
    px, py = tile_center(7, 4)                                    # 4 right, 3 down: 5 tiles
    enc.encode(obs_at(100, [eye(WALK, 50)], {"x": px, "y": py}))
    enc.encode(obs_at(102, [eye(ATTACK, 52)], {"x": px, "y": py}))
    # 1 tile further off along the line's normal (-0.6, 0.8).
    o, _ = enc.encode(obs_at(104, [eye(ATTACK, 54)], {"x": px - 24, "y": py + 32}))
    r = o["enemies"][0]
    assert not r[EF["beam_pending"]:EF["beam_sin"] + 1].any()
    assert r[EF["aim_pending"]:] == pytest.approx([1, 0.6, -0.8, 0.8, 0.6], abs=1e-5)
    x, y = tile_center(3, 1)
    o, _ = enc.encode(obs_at(106, [eye(ATTACK, 56)], lasers=[laser(x, y, 36.9)]))
    assert not o["enemies"][0, EF["aim_pending"]:].any()


def test_an_eye_right_on_top_of_him_has_no_line():
    x, y = tile_center(3, 1)
    t = EnemyTracks().update(obs_at(100, [{**vis(3, 1, ATTACK, 50), "type": 60}],
                                    {"x": x, "y": y}))[0]
    assert t.aimed and t.axis == (0.0, 0.0)


def turns(enc, frame, angles, left, x=320.0, y=280.0):
    """The `turn` of the beams from (x, y), by the direction each points in."""
    beams = [{**laser(x, y, a), "timeout": left} for a in angles]
    o, _ = enc.encode(obs_at(frame, [], lasers=beams))
    h = o["hazards"][o["hazards_mask"]]
    f = S.HAZARD_FEATURES.index
    deg = np.degrees(np.arctan2(h[:, f("sin")], h[:, f("cos")]))
    return {round(float(d)): float(t) for d, t in zip(deg, h[:, f("turn")], strict=True)}


def test_a_spinning_cross_shows_how_fast_it_turns():
    enc = Encoder()
    cross = np.array([0, 90, 180, -90])
    assert turns(enc, 100, cross, 60) == {0: 0, 90: 0, 180: 0, -90: 0}      # just appeared
    assert turns(enc, 102, cross, 58) == {0: 0, 90: 0, 180: 0, -90: 0}      # still
    got = turns(enc, 104, cross + 4, 56)                    # through +-180, too
    assert len(got) == 4 and list(got.values()) == pytest.approx([1.0] * 4, abs=1e-4)
    got = turns(enc, 108, cross[::-1] - 2, 52)              # 4 updates, back, in another order
    assert list(got.values()) == pytest.approx([-0.75] * 4, abs=1e-4)


def test_another_beam_is_not_one_that_turned():
    enc = Encoder()
    turns(enc, 100, [0], 20)
    assert turns(enc, 102, [3], 40) == {3: 0}               # fired anew: more time left
    assert turns(enc, 104, [3 + 60], 38) == {63: 0}         # too far to have turned
    assert turns(enc, 106, [66], 36, x=420.0) == {66: 0}    # from somewhere else
    enc.reset()
    assert turns(enc, 108, [70], 34, x=420.0) == {70: 0}


def test_two_beams_from_one_place_are_told_apart_by_the_time_they_have_left():
    enc = Encoder()
    def obs(frame, *beams):
        zs = [{**laser(320.0, 280.0, a), "timeout": left} for a, left in beams]
        return enc.encode(obs_at(frame, [], lasers=zs))[0]["hazards"]
    obs(100, (10, 50), (12, 20))
    h = obs(102, (12, 48), (13, 18))                        # the older one turned 1, not 2
    f = S.HAZARD_FEATURES.index
    left = {round(float(np.degrees(np.arctan2(r[f("sin")], r[f("cos")])))): float(r[f("turn")])
            for r in h[:2]}
    assert left == pytest.approx({12: 0.5, 13: 0.25}, abs=1e-4)


def test_a_log_without_ages_has_no_tracks():
    n = vis(3, 4, ATTACK, 50)
    del n["age"]
    o, _ = Encoder().encode(obs_at(100, [n]))
    assert not o["enemies"][0, EF["state_time"]:].any()


@pytest.mark.parametrize("var,hurts", [(22, 1), (23, 1), (25, 0), (26, 0), (94, 0)])
def test_creep_that_hurts(var, hurts):
    blob = {"x": 340, "y": 300, "size": 20, "scale": 1.0, "timeout": 30, "var": var}
    o, _ = Encoder().encode(raw_obs(creep=[blob]))
    assert o["hazards"][0, S.HAZARD_FEATURES.index("creep_hurts")] == hurts


def test_explosive_tears():
    j = S.PLAYER_FEATURES.index("explosive_tears")
    for over, want in (({}, 0), ({"explosive": True}, 1), ({"weapons": 1 << 5}, 1)):
        o, _ = Encoder().encode(raw_obs(player=over))
        assert o["player"][j] == want


def spike_obs(frame, up):
    o = raw_obs(frame=1000 + frame)
    o["room"]["frame"] = frame
    o["room"]["grid"] = grid_1x1({(8, 4): (9, 0 if up else 1, COLL_NONE)}, o["room"]["doors"])
    return o


def test_retracting_spikes_show_their_state_and_timing():
    enc = Encoder()
    r, c = S.WINDOW_H // 2, S.WINDOW_W // 2 + 1
    want = {10: (1, 0, 0), 20: (1, 0, 0), 30: (1, 1, 1), 60: (1, 1, 0.5), 88: (1, 1, 1 / 30),
            90: (1, 0, 1), 120: (1, 0, 0.5)}
    for frame, (spikes, down, flip) in want.items():
        o, _ = enc.encode(spike_obs(frame, up=not 30 <= frame < 90))
        got = [o["tiles"][r, c, CH[k]] for k in ("spikes", "spikes_down", "spikes_flip")]
        assert got == pytest.approx([spikes, down, flip]), frame
    # No flip for a period and a bit: they have stopped.
    o, _ = enc.encode(spike_obs(90 + 71, up=True))
    assert o["tiles"][r, c, CH["spikes_flip"]] == 1
    # The next room starts from nothing seen.
    o, _ = enc.encode(spike_obs(4, up=False))
    assert o["tiles"][r, c, CH["spikes_flip"]] == 0


def test_the_other_channels_dont_change_with_the_spikes():
    a, _ = Encoder().encode(spike_obs(10, up=True))
    b, _ = Encoder().encode(spike_obs(10, up=False))
    n = CH["spikes_down"]
    np.testing.assert_array_equal(a["tiles"][..., :n], b["tiles"][..., :n])


def test_a_living_bishop_shields_the_others():
    """The game calls them hurtable (C47): 72% of the lined-up shots went at them."""
    def seen(*npcs):
        raw = raw_obs(npcs=list(npcs))
        enc, world = Encoder(), World()
        o, _ = enc.encode(raw)
        world.update(raw)
        by_x = {round(float(r[EF["dx"]])): r[EF["is_invulnerable"]] for r in o["enemies"]}
        return by_x[-4], by_x[4], [e.type for e in world.targets]

    other, bishop = npc(3, 4, type=836, age=9), npc(11, 4, type=805, age=9)
    assert seen(other, bishop) == (1, 0, [805])
    assert seen({**other, "type": 805}, bishop) == (0, 0, [805, 805])     # not each other
    for over in ({"hp": 0}, {"active": False}, {"eflags": S.ENTITY_FLAG_FRIENDLY}):
        raw = raw_obs(npcs=[other, {**bishop, **over}])
        o, _ = Encoder().encode(raw)
        world = World()
        world.update(raw)
        assert o["enemies"][0, EF["is_invulnerable"]] == 0
        assert 836 in [e.type for e in world.targets]


def test_the_shield_ends_with_the_bishop():
    enc = Encoder()
    other, bishop = npc(3, 4, type=836, age=9), npc(11, 4, type=805, age=9)
    enc.encode(obs_at(100, [other, bishop]))
    o, _ = enc.encode(obs_at(102, [{**other, "age": 11}]))
    assert o["enemies"][0, EF["is_invulnerable"]] == 0
    assert o["enemies"][0, EF["state_time"]] == 0                  # it has just changed
