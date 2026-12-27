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
    # relative, tiles per update: NPC moves 1 x Velocity, the player 2 x (v6)
    assert second[EF["vx"]] == pytest.approx((4.0 * 1 - 2.0 * 2) / 40)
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
    assert pr[0][PRF["tca"]] == pytest.approx((5 / (10 / 40)) / S.TCA_HORIZON)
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


# --------------------------------------------------------------------------- schema v5


def test_v5_player_tear_flags_radius_and_cooldown():
    obs, _ = enc(raw_obs(player={"fire_delay": 6.0, "spectral": True, "homing": True}))
    p = obs["player"]
    assert p[PF["radius"]] == pytest.approx(10 / 40)
    assert p[PF["fire_cooldown"]] == pytest.approx(6 / S.FIRE_DELAY_SCALE)
    assert p[PF["spectral"]] == 1 and p[PF["homing_tears"]] == 1 and p[PF["piercing"]] == 0
    # FireDelay goes negative while a tear is ready: clipped to 0.
    obs, _ = enc(raw_obs(player={"fire_delay": -3.0}))
    assert obs["player"][PF["fire_cooldown"]] == 0


def test_v5_enemy_attack_state_height_champion_and_exploders():
    raw = raw_obs(npcs=[
        npc(8, 4, state=8, champion=2),               # 1 tile right: ATTACK, champion
        npc(7, 2, state=6, off_y=-60.0),              # 2 up: JUMP, 1.5 tiles in the air
        npc(3, 4, type=25, state=4, champion=-1),     # 4 left: Boom Fly, moving
    ])
    e = enc(raw)[0]["enemies"]
    assert e[0][EF["attacking"]] == 1 and e[0][EF["is_champion"]] == 1
    assert e[0][EF["jumping"]] == 0 and e[0][EF["height"]] == 0
    assert e[1][EF["jumping"]] == 1 and e[1][EF["height"]] == pytest.approx(1.5)
    assert e[1][EF["attacking"]] == 0
    assert e[2][EF["explodes_on_death"]] == 1 and e[2][EF["is_champion"]] == 0


def test_exploders_are_told_by_type_and_variant():
    raw = raw_obs(npcs=[npc(8, 4, type=250, var=0),       # Ticking Spider: explodes
                        npc(9, 4, type=55, var=1),        # Kamikaze Leech: explodes
                        npc(10, 4, type=25, var=1),       # a fly variant that doesn't
                        npc(11, 4, type=55, var=0)])      # plain Leech: doesn't
    e = enc(raw)[0]["enemies"]
    assert e[:4, EF["explodes_on_death"]].tolist() == [1, 1, 0, 0]


def test_poison_mind_black_maw_and_black_bony_explode():
    raw = raw_obs(npcs=[npc(8, 4, type=301), npc(9, 4, type=225), npc(10, 4, type=277),
                        npc(11, 4, type=227, var=1)])     # another bony: doesn't
    e = enc(raw)[0]["enemies"]
    assert e[:4, EF["explodes_on_death"]].tolist() == [1, 1, 1, 0]


def test_v5_charmed_and_friendly_npcs_are_not_enemies():
    raw = raw_obs(npcs=[npc(8, 4, eflags=S.ENTITY_FLAG_FRIENDLY | 4),
                        npc(9, 4, eflags=S.ENTITY_FLAG_CHARM),
                        npc(10, 4, eflags=4)])            # FLAG_APPEAR only: still an enemy
    obs, _ = enc(raw)
    assert obs["enemies_mask"].sum() == 1
    assert obs["enemies"][0][EF["dx"]] == pytest.approx(3)


def test_v5_projectile_flags_and_harmless_shots_dropped():
    raw = raw_obs(player={"vx": 0.0}, projectiles=[
        projectile(12, 4, -10, 0, flags=1 | 2, fall_accel=0.8),   # SMART | EXPLODE
        projectile(7, 1, 0, -10, flags=(1 << 11) | (1 << 13)),    # ORBIT_CW | NO_WALL_COLLIDE
        projectile(9, 4, 0, 0, flags=(1 << 31) | (1 << 7)),       # CANT_HIT_PLAYER: dropped
    ])
    obs, _ = enc(raw)
    assert obs["projectiles_mask"].sum() == 2
    first, second = obs["projectiles"][0], obs["projectiles"][1]
    assert first[PRF["homing"]] == 1 and first[PRF["explodes"]] == 1 and first[PRF["curved"]] == 0
    assert first[PRF["fall_accel"]] == pytest.approx(0.8 / 40)
    assert second[PRF["curved"]] == 1 and second[PRF["homing"]] == 0


def test_v5_effects_are_hazards_and_slots_are_rocks():
    from tests.fixtures import tile_center
    sx, sy = tile_center(9, 4)
    raw = raw_obs(
        effects=[{"x": 340, "y": 340, "vx": 0, "vy": 0, "size": 30, "var": 1, "scale": 1,
                  "timeout": 0, "state": 0, "age": 2, "rot": 0, "spawner": 0}],
        slots=[{"x": sx, "y": sy, "vx": 0, "vy": 0, "size": 16, "var": 2, "sub": 0, "coll": 4},
               {"x": sx, "y": sy + 40, "vx": 0, "vy": 0, "size": 16, "var": 2, "sub": 0,
                "coll": 0}],                                       # broken machine: passable
    )
    obs, _ = enc(raw)
    HF = {n: i for i, n in enumerate(S.HAZARD_FEATURES)}
    h = obs["hazards"][0]
    assert obs["hazards_mask"].sum() == 1
    assert h[HF["is_effect"]] == 1 and h[HF["is_bomb"]] == 0
    assert (h[HF["dx"]], h[HF["dy"]]) == pytest.approx((0, 1))
    assert h[HF["radius"]] == pytest.approx(30 / 40)
    t = obs["tiles"]
    assert t[4, 9, CH["rock"]] == 1 and t[5, 9, CH["rock"]] == 0


def test_enemy_and_projectile_velocities_use_their_own_units():
    """Schema v6: the player moves 2 x Velocity per update, NPCs and shots 1 x Velocity
    (measured 2026-12-19). Velocities are relative to the player in tiles per update."""
    raw = raw_obs(
        player={"vx": 2.0, "vy": 0.0},                       # 4 world units/update east
        npcs=[npc(10, 4, vx=3.0, vy=0.0)],           # 3 world units/update east
        projectiles=[projectile(11, 4, -8.0, 0.0)],  # 4 tiles east, 8 units/update west
    )
    obs, _ = Encoder().encode(raw)
    ef, pf = S.ENEMY_FEATURES, S.PROJECTILE_FEATURES
    assert obs["player"][S.PLAYER_FEATURES.index("vx")] == pytest.approx(4 / 40)
    assert obs["enemies"][0, ef.index("vx")] == pytest.approx((3 - 4) / 40)
    assert obs["projectiles"][0, pf.index("vx")] == pytest.approx((-8 - 4) / 40)
    # Closing at 12 units/update from 160 units away: 13.3 updates to closest approach.
    assert obs["projectiles"][0, pf.index("tca")] == pytest.approx(160 / 12 / S.TCA_HORIZON)


def _path_feats(obs):
    return [float(obs["player"][PF[k]]) for k in ("path_dx", "path_dy", "path_dist", "path_none")]


def test_v7_path_hint_straight_line_to_the_nearest_enemy():
    obs, _ = enc(raw_obs(npcs=[npc(11, 4), npc(2, 4)]))     # player at (7, 4)
    dx, dy, dist, none = _path_feats(obs)
    assert (dx, dy, none) == (1.0, 0.0, 0.0)
    assert dist == pytest.approx(4 / S.PATH_DIST_SCALE)


def test_v7_path_hint_goes_around_rocks():
    # A rock wall at col 9 from row 2 to row 7 (row 1 open): the way is up and over.
    cells = {(9, r): (GRID_ROCK, 1, COLL_SOLID) for r in range(2, 8)}
    obs, _ = enc(raw_obs(room={"grid": grid_1x1(cells)}, npcs=[npc(11, 4)]))
    dx, dy, dist, none = _path_feats(obs)
    assert none == 0.0 and dy < 0 and dx > 0
    assert dist * S.PATH_DIST_SCALE > 4 + 1e-3


def test_v7_path_hint_none_without_a_reachable_enemy():
    cells = {(9, r): (GRID_ROCK, 1, COLL_SOLID) for r in range(1, 8)}
    walled, _ = enc(raw_obs(room={"grid": grid_1x1(cells)}, npcs=[npc(11, 4)]))
    empty, _ = enc(raw_obs(npcs=[]))
    friendly, _ = enc(raw_obs(npcs=[npc(10, 4, eflags=S.ENTITY_FLAG_FRIENDLY)]))
    for obs in (walled, empty):
        assert _path_feats(obs) == [0.0, 0.0, 1.0, 1.0]
    assert _path_feats(friendly)[3] == 1.0


def test_v7_fast_numpy_field_matches_the_shared_one():
    from bridge import pathing
    rng = np.random.default_rng(0)
    for _ in range(200):
        h, w = rng.integers(3, 17), rng.integers(3, 29)
        passable = rng.random((h, w)) > rng.uniform(0, 0.5)
        sources = rng.random((h, w)) < 0.03
        a = pathing.field_np(passable, sources)
        b = pathing.field(np, passable, sources)
        assert a.dtype == b.dtype and np.array_equal(a, b)
