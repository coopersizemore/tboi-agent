"""Synthetic raw observations shaped like mod/extract.lua output.

Geometry of a 1x1 room: 15x9 grid including walls, tile 40 units.
Grid index 0's world position (g0) is (60, 140) here; tile (col, row) has its
center at (60 + 40*col, 140 + 40*row).
"""

from __future__ import annotations

from bridge.schema import SCHEMA_VERSION

W, H = 15, 9
G0 = (60.0, 140.0)

GRID_WALL, GRID_DOOR, GRID_ROCK, GRID_POOP, GRID_PIT = 15, 16, 2, 14, 7
GRID_SPIKES, GRID_PLATE = 8, 20
COLL_NONE, COLL_PIT, COLL_SOLID, COLL_WALL = 0, 1, 3, 4


def tile_center(col: int, row: int) -> tuple[float, float]:
    return G0[0] + 40 * col, G0[1] + 40 * row


def grid_1x1(cells: dict[tuple[int, int], tuple[int, int, int]] | None = None,
             doors: list[dict] | None = None) -> dict:
    """Walls on the border, open floor inside, plus `cells` {(col,row): (type,state,coll)}."""
    types, states, colls = [], [], []
    door_idx = {d["idx"] for d in (doors or [])}
    for r in range(H):
        for c in range(W):
            i = r * W + c
            border = r in (0, H - 1) or c in (0, W - 1)
            if i in door_idx:
                t, s, k = GRID_DOOR, 0, COLL_WALL
            elif border:
                t, s, k = GRID_WALL, 0, COLL_WALL
            else:
                t, s, k = 0, 0, COLL_NONE
            t, s, k = (cells or {}).get((c, r), (t, s, k))
            types.append(t)
            states.append(s)
            colls.append(k)
    j = lambda xs: ",".join(map(str, xs))  # noqa: E731
    return {"types": j(types), "states": j(states), "colls": j(colls)}


def raw_obs(**over) -> dict:
    """A raw `obs` message: player at the room center, one door on top open."""
    px, py = tile_center(7, 4)
    doors = [{"slot": 1, "idx": 7, "open": True, "locked": False,
              "target_type": 1, "target_idx": 60}]
    msg = {
        "v": SCHEMA_VERSION, "t": "obs", "frame": 100, "step": 50, "mode": "record",
        "timeout": False,
        "wait_ms": 0, "stale_acts": 0, "human": 0, "build_ms": 0.4,
        "player": {
            "x": px, "y": py, "vx": 2.0, "vy": 0.0, "size": 10,
            "hearts": 6, "max_hearts": 6, "soul": 2, "black_mask": 0, "bone": 0,
            "eternal": 0, "iframes": 0, "speed": 1.0, "max_fire_delay": 10.0,
            "fire_delay": 0.0, "shot_speed": 1.0, "range": 260.0, "damage": 3.5,
            "can_fly": False, "weapons": 1 << 1, "active": 0, "active_charge": 0,
            "active_max": 0,
        },
        "npcs": [], "projectiles": [], "tears": [], "lasers": [], "creep": [],
        "pickups": [], "bombs": [], "truncated": {},
        "room": {
            "shape": 1, "type": 1, "w": W, "h": H, "tl_x": 80.0, "tl_y": 160.0,
            "g0_x": G0[0], "g0_y": G0[1], "frame": 90, "clear": False, "ambush": False,
            "alive": 0, "stage": 1, "stage_type": 0, "idx": 71, "doors": doors,
            "grid": grid_1x1(doors=doors),
        },
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(msg.get(k), dict):
            msg[k] = {**msg[k], **v}
        else:
            msg[k] = v
    return msg


def npc(col: float, row: float, **over) -> dict:
    x, y = tile_center(0, 0)
    d = {"x": x + 40 * col, "y": y + 40 * row, "vx": 0.0, "vy": 0.0, "size": 13,
         "type": 10, "var": 0, "sub": 0, "hp": 10, "max_hp": 10, "active": True,
         "vuln": True, "boss": False, "flying": False, "invinc": False, "coll": 4,
         "visible": True}
    d.update(over)
    return d


def projectile(col: float, row: float, vx: float, vy: float, **over) -> dict:
    x, y = tile_center(0, 0)
    d = {"x": x + 40 * col, "y": y + 40 * row, "vx": vx, "vy": vy, "size": 7,
         "height": -23.0, "fall_speed": 0.0, "fall_accel": 0.0, "var": 0}
    d.update(over)
    return d
