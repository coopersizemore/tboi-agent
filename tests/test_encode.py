import numpy as np
import pytest

from bridge import schema as S
from bridge.encode import CH, Encoder, empty_obs
from tests.fixtures import (
    COLL_PIT,
    COLL_SOLID,
    GRID_PIT,
    GRID_PLATE,
    GRID_POOP,
    GRID_ROCK,
    grid_1x1,
    npc,
    projectile,
    raw_obs,
)

PF = {n: i for i, n in enumerate(S.PLAYER_FEATURES)}
EF = {n: i for i, n in enumerate(S.ENEMY_FEATURES)}
PRF = {n: i for i, n in enumerate(S.PROJECTILE_FEATURES)}


def enc(raw, prev=(0, 0)):
    return Encoder().encode(raw, prev)


def test_output_matches_obs_spec():
    obs, _ = enc(raw_obs())
    assert set(obs) == set(S.OBS_SPEC)
    for k, (shape, dtype) in S.OBS_SPEC.items():
        assert obs[k].shape == shape, k
        assert obs[k].dtype == np.dtype(dtype), k
    assert set(empty_obs()) == set(S.OBS_SPEC)


def test_player_features():
    obs, _ = enc(raw_obs(), prev=(S.MOVE.index("E"), S.SHOOT.index("N")))
    p = obs["player"]
    assert p[PF["vx"]] == pytest.approx(2.0 * 2 / 40)
    assert p[PF["red"]] == pytest.approx(6 / 24)
    assert p[PF["soul"]] == pytest.approx(2 / 24)
    assert p[PF["range"]] == pytest.approx(260 / 40 / 10)
    assert p[PF["weapon_normal"]] == 1 and p[PF["weapon_charge"]] == 0
    assert p[PF["prev_move_E"]] == 1 and p[PF["prev_shoot_N"]] == 1
    assert p[PF["prev_move_none"]] == 0


def test_charge_weapon_flag():
    obs, _ = enc(raw_obs(player={"weapons": 1 << 2}))   # WEAPON_BRIMSTONE
    assert obs["player"][PF["weapon_charge"]] == 1


def test_enemies_relative_sorted_masked_and_flags():
    raw = raw_obs(npcs=[
        npc(10, 4, vx=4.0),                      # 3 tiles right of the player (7,4)
        npc(7, 2, boss=True, coll=0),            # 2 tiles up, intangible
        npc(3, 4, active=False),                 # inactive: excluded
        npc(5, 5, type=33),                      # fireplace: not an enemy
    ])
    obs, _ = enc(raw)
    assert obs["enemies_mask"].tolist()[:3] == [True, True, False]
    first, second = obs["enemies"][0], obs["enemies"][1]
    assert (first[EF["dx"]], first[EF["dy"]]) == pytest.approx((0, -2))
    assert first[EF["is_boss"]] == 1 and first[EF["is_intangible"]] == 1
    assert (second[EF["dx"]], second[EF["dy"]]) == pytest.approx((3, 0))
    assert second[EF["vx"]] == pytest.approx((4.0 - 2.0) * 2 / 40)   # relative, per update
    assert second[EF["hp_frac"]] == 1


def test_enemy_overflow_keeps_nearest():
    npcs = [npc(1 + i % 13, 1 + i // 13) for i in range(20)]
    obs, info = enc(raw_obs(npcs=npcs))
    assert obs["enemies_mask"].all()
    assert info.overflow == {"enemies": 4}
    d = np.hypot(obs["enemies"][:, EF["dx"]], obs["enemies"][:, EF["dy"]])
    assert np.all(np.diff(d) >= -1e-6)


def test_projectiles_threats_first():
    raw = raw_obs(player={"vx": 0.0}, projectiles=[
        projectile(9, 4, 0, 10),     # 2 tiles right, moving down: misses by 2 -> not a threat
        projectile(12, 4, -10, 0),   # 5 tiles right, coming straight at the player
        projectile(7, 1, 0, -10),    # 3 tiles up, moving away
    ])
    obs, _ = enc(raw)
    pr = obs["projectiles"]
    assert pr[0][PRF["dx"]] == pytest.approx(5)          # the incoming one first
    assert pr[1][PRF["dx"]] == pytest.approx(2)          # then the rest by distance
    assert pr[2][PRF["dy"]] == pytest.approx(-3)
    assert pr[0][PRF["dca"]] == pytest.approx(0, abs=1e-6)
    assert pr[0][PRF["tca"]] == pytest.approx((5 / (10 * 2 / 40)) / S.TCA_HORIZON)
    assert pr[0][PRF["height"]] == pytest.approx(-23 / 40)
    assert obs["projectiles_mask"].sum() == 3


def test_hazards_creep_and_laser():
    raw = raw_obs(
        creep=[{"x": 340, "y": 300, "size": 20, "scale": 1, "timeout": 10, "var": 22}],
        lasers=[{"x": 60, "y": 300, "ex": 620, "ey": 300, "size": 10, "angle": 0,
                 "timeout": 5, "circle": False, "radius": 0, "var": 1}],
    )
    obs, _ = enc(raw)
    hz = obs["hazards"]
    HF = {n: i for i, n in enumerate(S.HAZARD_FEATURES)}
    assert obs["hazards_mask"].sum() == 2
    laser = hz[0] if hz[0][HF["is_laser"]] else hz[1]
    assert laser[HF["length"]] == pytest.approx(14)
    assert laser[HF["cos"]] == pytest.approx(1)


def test_tile_window_centered_with_walls_doors_and_obstacles():
    doors = [{"slot": 1, "idx": 7, "open": False, "locked": False,
              "target_type": 1, "target_idx": 0}]
    cells = {(8, 4): (GRID_ROCK, 1, COLL_SOLID), (6, 4): (GRID_POOP, 0, COLL_SOLID),
             (7, 5): (GRID_PIT, 0, COLL_PIT), (2, 2): (GRID_PLATE, 0, 0)}
    raw = raw_obs(room={"grid": grid_1x1(cells, doors), "doors": doors},
                  npcs=[npc(9, 4, type=33, active=False)])
    obs, _ = enc(raw)
    t = obs["tiles"]                     # player tile (7,4) -> window center (row 4, col 7)
    assert t[4, 8, CH["rock"]] == 1
    assert t[4, 6, CH["shootable"]] == 1
    assert t[4, 9, CH["shootable"]] == 1           # fireplace entity rasterized
    assert t[5, 7, CH["pit"]] == 1
    assert t[0, 7, CH["door_closed"]] == 1 and t[0, 7, CH["wall"]] == 0
    assert t[2, 2, CH["plate"]] == 1
    assert t[0, 0, CH["wall"]] == 1 and t[4, 4, :].sum() == 0


def test_window_off_center_marks_outside_as_wall():
    from tests.fixtures import tile_center
    x, y = tile_center(1, 1)             # top-left corner of the floor
    obs, _ = enc(raw_obs(player={"x": x, "y": y}))
    t = obs["tiles"]
    # Window rows 0..2 / cols 0..5 are outside the room (row<0 or col<0) -> wall.
    assert t[0:3, :, CH["wall"]].all() and t[:, 0:6, CH["wall"]].all()
    assert t[4, 7, CH["wall"]] == 0      # the player's own tile is floor


def test_grid_cached_between_messages_and_missing_detected():
    e = Encoder()
    first = raw_obs()
    e.encode(first)
    no_grid = raw_obs()
    del no_grid["room"]["grid"]
    obs, info = e.encode(no_grid)
    assert not info.grid_missing and obs["tiles"][0, 0, CH["wall"]] == 1
    other_room = raw_obs(room={"idx": 99})
    del other_room["room"]["grid"]
    _, info = e.encode(other_room)
    assert info.grid_missing


def test_player_offset_within_tile():
    from tests.fixtures import tile_center
    x, y = tile_center(7, 4)
    obs, _ = enc(raw_obs(player={"x": x + 14, "y": y - 30}))   # -30 rounds to the tile above
    assert obs["player"][PF["tile_dx"]] == pytest.approx(14 / 40)
    assert obs["player"][PF["tile_dy"]] == pytest.approx(10 / 40)
    assert obs["tiles"][4, 7, CH["wall"]] == 0


def test_pressed_plate_is_not_marked():
    obs, _ = enc(raw_obs(room={"grid": grid_1x1({(2, 2): (GRID_PLATE, 3, 0),
                                                 (3, 2): (GRID_PLATE, 0, 0)})}))
    t = obs["tiles"]
    assert t[2, 2, CH["plate"]] == 0 and t[2, 3, CH["plate"]] == 1


def test_bombs_are_hazards_with_blast_radius_and_age():
    raw = raw_obs(bombs=[{"x": 380, "y": 300, "vx": 0, "vy": 0, "size": 12, "var": 3,
                          "spawner": 404, "age": 45, "radius_mult": 1.0}])
    obs, _ = enc(raw)
    HF = {n: i for i, n in enumerate(S.HAZARD_FEATURES)}
    assert obs["hazards_mask"].sum() == 1
    h = obs["hazards"][0]
    assert h[HF["is_bomb"]] == 1 and h[HF["is_creep"]] == 0
    assert h[HF["dx"]] == pytest.approx(1)
    assert h[HF["radius"]] == pytest.approx(S.BOMB_BLAST_RADIUS / 40)
    assert h[HF["age"]] == pytest.approx(45 / S.BOMB_AGE_SCALE)
