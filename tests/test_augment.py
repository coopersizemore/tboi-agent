import numpy as np
import pytest

from bridge import schema as S
from bridge.encode import Encoder
from tests.fixtures import (
    COLL_SOLID,
    GRID_ROCK,
    H,
    W,
    grid_1x1,
    npc,
    projectile,
    raw_obs,
    tile_center,
)
from train import augment as A


def _batch(obs_list):
    return {k: np.stack([o[k] for o in obs_list]) for k in S.OBS_SPEC}


def _scene(mirror_x=False, mirror_y=False):
    """Player in the room's center tile (7, 4) but off its center (so `tile_dx/dy` are
    nonzero); mirroring the room about its center mirrors everything about the player."""
    def c(col):
        return W - 1 - col if mirror_x else col

    def r(row):
        return H - 1 - row if mirror_y else row

    sx, sy = (-1 if mirror_x else 1), (-1 if mirror_y else 1)
    door_idx = (H - 1) * W + 7 if mirror_y else 7
    doors = [{"slot": 3 if mirror_y else 1, "idx": door_idx, "open": True, "locked": False,
              "target_type": 1, "target_idx": 60}]
    grid = grid_1x1({(c(3), r(2)): (GRID_ROCK, 1, COLL_SOLID),
                     (c(10), r(6)): (GRID_ROCK, 1, COLL_SOLID)}, doors=doors)
    cx, cy = tile_center(7, 4)
    return raw_obs(
        player={"x": cx + 6 * sx, "y": cy - 9 * sy, "vx": 2.0 * sx, "vy": 0.5 * sy},
        npcs=[npc(c(10), r(3), vx=1.0 * sx, vy=-0.5 * sy),
              npc(c(2), r(6), vx=0.0, vy=1.0 * sy, flying=True)],
        projectiles=[projectile(c(9), r(4), -3.0 * sx, 0.2 * sy),
                     projectile(c(4), r(1), 1.0 * sx, 2.0 * sy)],
        room={"doors": doors, "grid": grid},
    )


def _encode(raw, prev):
    obs, _ = Encoder().encode(raw, prev)
    return obs


E, NE, W_, S_, N = (S.MOVE.index(x) for x in ("E", "NE", "W", "S", "N"))


@pytest.mark.parametrize("axis", [0, 1])
def test_mirror_matches_encoding_the_mirrored_scene(axis):
    prev = (NE, S.SHOOT.index("E"))
    orig = _batch([_encode(_scene(), prev)])
    mirrored_prev = (A.MOVE_PERM[axis][prev[0]], A.SHOOT_PERM[axis][prev[1]])
    want = _batch([_encode(_scene(mirror_x=axis == 0, mirror_y=axis == 1), mirrored_prev)])
    got, _, _ = A.mirror(orig, np.array([E]), np.array([1]), axis)
    for k in S.OBS_SPEC:
        np.testing.assert_allclose(got[k], want[k], atol=1e-5, err_msg=k)


@pytest.mark.parametrize("axis", [0, 1])
def test_mirror_turns_a_turning_beam_the_other_way(axis):
    def scene(sign):
        """A beam from the middle of the room, 30 then 33 degrees, or its mirror image."""
        x, y = tile_center(7, 4)
        enc = Encoder()
        for i, a in enumerate((30.0, 33.0)):
            a = sign * a if axis else (a if sign > 0 else 180.0 - a)
            c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
            z = {"x": x, "y": y, "size": 16.0, "angle": a, "timeout": 30 - 2 * i, "var": 1,
                 "circle": False, "radius": 0.0, "ex": x + 200 * c, "ey": y + 200 * s}
            out, _ = enc.encode(raw_obs(frame=100 + 2 * i, player={"x": x, "y": y},
                                        lasers=[z]))
        return out["hazards"]
    want = scene(-1)
    f = S.HAZARD_FEATURES.index("turn")
    assert scene(1)[0, f] == pytest.approx(0.75, abs=1e-5)
    np.testing.assert_allclose(scene(1) * A._HAZ_SIGN[axis], want, atol=1e-5)


def test_label_permutations():
    assert S.MOVE[A.MOVE_PERM[0][S.MOVE.index("NE")]] == "NW"
    assert S.MOVE[A.MOVE_PERM[1][S.MOVE.index("NE")]] == "SE"
    assert S.MOVE[A.MOVE_PERM[0][S.MOVE.index("N")]] == "N"
    assert S.SHOOT[A.SHOOT_PERM[0][S.SHOOT.index("E")]] == "W"
    assert S.SHOOT[A.SHOOT_PERM[1][S.SHOOT.index("E")]] == "E"
    assert S.SHOOT[A.SHOOT_PERM[1][S.SHOOT.index("N")]] == "S"
    for perm in (*A.MOVE_PERM.values(), *A.SHOOT_PERM.values()):
        np.testing.assert_array_equal(perm[perm], np.arange(len(perm)))


def test_l_shaped_rooms_swap_corners():
    room = np.zeros((1, len(S.ROOM_FEATURES)), np.float32)
    room[0, S.ROOM_FEATURES.index("shape_LTL")] = 1
    obs = {k: np.zeros((1, *s), d) for k, (s, d) in S.OBS_SPEC.items()} | {"room": room}
    for axis, want in ((0, "shape_LTR"), (1, "shape_LBL")):
        got, _, _ = A.mirror(obs, np.zeros(1, int), np.zeros(1, int), axis)
        assert got["room"][0, S.ROOM_FEATURES.index(want)] == 1


def test_mirror_twice_is_identity_and_random_mirror_mixes():
    rng = np.random.default_rng(0)
    obs = {k: rng.normal(size=(64, *s)).astype(np.float32) for k, (s, _) in S.OBS_SPEC.items()}
    move, shoot = rng.integers(0, 9, 64), rng.integers(0, 5, 64)
    for ax in (0, 1):
        o1, m1, s1 = A.mirror(obs, move, shoot, ax)
        o2, m2, s2 = A.mirror(o1, m1, s1, ax)
        for k in obs:
            np.testing.assert_array_equal(o2[k], obs[k])
        np.testing.assert_array_equal(m2, move)
        np.testing.assert_array_equal(s2, shoot)
    o, m, s = A.random_mirror(obs, move, shoot, rng)
    changed = m != move
    assert 0 < changed.sum() < 64
    same = (m == move) & (s == shoot)
    assert o["player"].shape == obs["player"].shape and same.any()
