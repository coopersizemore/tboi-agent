"""agent/shield.py: predicted-collision veto (prototype)."""

from agent import shield as SH
from bridge import schema as S

ROOM = {"tl_x": 60.0, "tl_y": 140.0, "g0_x": 40.0, "g0_y": 120.0, "w": 15, "h": 9}
UP, RIGHT, DOWN, LEFT = (S.MOVE_VEC.index(v) for v in ((0, -1), (1, 0), (0, 1), (-1, 0)))


def raw(projectiles=(), lasers=(), npcs=(), x=300.0, y=280.0):
    return {"player": {"x": x, "y": y, "vx": 0.0, "vy": 0.0, "speed": 1.0, "size": 10.0},
            "room": ROOM, "projectiles": list(projectiles), "lasers": list(lasers),
            "npcs": list(npcs)}


def shot(x, y, vx, vy, size=5.0):
    return {"x": x, "y": y, "vx": vx, "vy": vy, "size": size}


def test_no_threats_keeps_every_move():
    for m in range(S.N_MOVE):
        assert SH.choose(raw(), m)[:2] == (m, False)
    assert (SH.first_hit(raw()) >= SH.NO_HIT).all()


def test_running_into_a_shot_is_vetoed_for_a_safe_move():
    # A fast shot coming from the left along Isaac's row: walking left into it is unsafe.
    r = raw([shot(220.0, 280.0, 8.0, 0.0)])
    cfg = SH.ShieldConfig(horizon=12, commit=0)
    fh = SH.first_hit(r, cfg)
    assert fh[LEFT] < SH.NO_HIT
    move, vetoed, _ = SH.choose(r, LEFT, cfg)
    assert vetoed and fh[move] >= SH.NO_HIT and move != LEFT


def test_escape_rule_lets_a_move_through_while_escape_remains():
    # Standing still: held for the whole horizon it is hit, but after one decision
    # step Isaac can still sidestep, so the escape rule doesn't intervene yet.
    r = raw([shot(240.0, 280.0, 6.0, 0.0)])
    assert SH.first_hit(r, SH.ShieldConfig(horizon=12, commit=0))[0] < SH.NO_HIT
    assert SH.choose(r, 0, SH.ShieldConfig(horizon=12, commit=2))[:2] == (0, False)


def test_shot_moving_away_is_ignored():
    r = raw([shot(260.0, 280.0, -8.0, 0.0)])
    assert (SH.first_hit(r, SH.ShieldConfig(commit=0)) >= SH.NO_HIT).all()


def test_laser_segment_blocks_moves_into_it():
    # A horizontal laser just above Isaac, alive for the whole horizon.
    las = {"x": 60.0, "y": 255.0, "ex": 600.0, "ey": 255.0, "size": 16.0, "timeout": 30,
           "circle": False}
    fh = SH.first_hit(raw(lasers=[las]), SH.ShieldConfig(horizon=12, commit=0))
    assert fh[UP] < SH.NO_HIT and fh[DOWN] >= SH.NO_HIT


def test_contact_only_when_enabled():
    npc = {"x": 250.0, "y": 280.0, "vx": 6.0, "vy": 0.0, "size": 13.0, "coll": 4,
           "active": True, "visible": True, "hp": 10.0}
    r = raw(npcs=[npc])
    assert (SH.first_hit(r, SH.ShieldConfig(commit=0)) >= SH.NO_HIT).all()
    assert SH.first_hit(r, SH.ShieldConfig(commit=0, contact=True))[LEFT] < SH.NO_HIT


def test_player_is_kept_inside_the_room():
    # Pressed against the left wall, walking left goes nowhere: a shot arriving there hits.
    r = raw([shot(70.0, 150.0, 0.0, 0.0, size=6.0)], x=71.0, y=180.0)
    fh = SH.first_hit(r, SH.ShieldConfig(horizon=12, commit=0))
    assert fh[UP] < SH.NO_HIT


def test_bounds_from_g0_match_the_game_and_the_sim():
    # Game: g0 (40, 120), interior 60..580 x 140..420. The sim's raw room has a different
    # tl_x/tl_y for the same g0-relative geometry; only g0 is used.
    pl = {"size": 10.0}
    game = SH._bounds(pl, ROOM)
    assert game == (70.0, 150.0, 570.0, 410.0)
    sim = SH._bounds(pl, {"tl_x": 40.0, "tl_y": 120.0, "g0_x": 60.0, "g0_y": 140.0,
                          "w": 15, "h": 9})
    assert sim == (90.0, 170.0, 590.0, 430.0)


def test_rocks_stop_the_predicted_player():
    # A rock tile right of Isaac: walking right he stays put, so a shot waiting just
    # past the rock can't reach him, and one arriving where he stands does.
    w, h = 15, 9
    colls = [4 if c in (0, w - 1) or r in (0, h - 1) else 0 for r in range(h) for c in range(w)]
    col, row = 8, 4                       # tile centre (360, 280) with g0 (40, 120)
    colls[row * w + col] = 3
    room = dict(ROOM, grid={"colls": ",".join(map(str, colls))})
    r = raw([shot(395.0, 280.0, 0.0, 0.0, size=6.0)], x=320.0, y=280.0)
    r["room"] = room
    cfg = SH.ShieldConfig(horizon=12, commit=0)
    assert SH.first_hit(r, cfg)[RIGHT] >= SH.NO_HIT       # blocked by the rock
    r["room"] = ROOM
    assert SH.first_hit(r, cfg)[RIGHT] < SH.NO_HIT        # no grid: walks into the shot


def test_vetoed_move_goes_to_the_policys_favourite_safe_move():
    r = raw([shot(220.0, 280.0, 8.0, 0.0)])
    cfg = SH.ShieldConfig(horizon=12, commit=0)
    fh = SH.first_hit(r, cfg)
    prefs = [0.0] * S.N_MOVE
    prefs[LEFT], prefs[DOWN] = 5.0, 3.0      # wants left (unsafe), then down
    assert fh[DOWN] >= SH.NO_HIT
    assert SH.choose(r, LEFT, cfg, prefs)[:2] == (DOWN, True)


def test_policy_combat_applies_the_shield_and_names_the_fighter():
    import numpy as np

    from agent.policy_combat import PolicyCombat
    from agent.world import World

    class Fixed:                      # a stand-in policy that always wants LEFT
        descriptor: dict = {}

        def probs(self, obs):
            pm = np.full(S.N_MOVE, 0.01)
            pm[LEFT] = 1.0
            return pm / pm.sum(), np.array([1.0] + [0.0] * (S.N_SHOOT - 1))

    w = World()
    r = raw([shot(220.0, 280.0, 8.0, 0.0)])
    w.raw = r
    plain = PolicyCombat(Fixed(), name="p")
    plain.observe({})
    assert plain.act(w)[0] == LEFT and plain.name == "p"
    # A shot coming fast along Isaac's row from the left, arriving within a step:
    # walking left into it leaves no escape, so the shield swaps the move.
    w.raw = raw([shot(250.0, 280.0, 12.0, 0.0)])
    sh = PolicyCombat(Fixed(), name="p", shield=SH.ShieldConfig())
    sh.observe({})
    move, _ = sh.act(w)
    assert sh.name == "p-shield"
    assert move != LEFT and sh.vetoes == 1 and sh.debug.extra["shield"][0] == LEFT
