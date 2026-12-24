"""eval/arrivals.py on hand-built logs."""

import json

from eval import arrivals

D6, STEAM_SALE, NAIL, BELT = 105, 64, 83, 28


def _line(n, active=D6, stage=1, pedestals=(), holding=False, room=1, at=(300, 300), **p):
    return json.dumps({"dir": "in", "msg": {"t": "obs", "player": {
        "x": at[0], "y": at[1], "hearts": 5, "soul": 2, "n_items": n, "active": active,
        "holding": holding, **p}, "room": {"stage": stage, "list_idx": room},
        "pickups": [{"var": 100, "sub": i, "x": x, "y": 280.0} for x, i in pedestals]}})


def test_items_come_from_the_pedestals_he_emptied():
    run = [json.dumps({"dir": "in", "msg": {"t": "event", "name": "game_started"}}),
           _line(1, pedestals=[(320, BELT), (520, STEAM_SALE)]),
           # Two pedestals of which one may be taken: the other vanishes with it.
           _line(1, pedestals=[(320, 0)], holding=True),
           _line(2, holding=True, room=2),                    # counted only in the next room
           _line(2, room=2),
           # A new active leaves the D6 on the pedestal, and the count dips meanwhile.
           _line(2, room=3, pedestals=[(320, NAIL)]),
           _line(1, room=3, active=0, pedestals=[(320, D6)], holding=True),
           _line(2, room=3, active=NAIL),
           _line(3, room=3, active=NAIL),                     # a gift: no pedestal
           _line(3, room=4, active=NAIL, stage=2),
           _line(3, room=5, active=NAIL, stage=4, coins=7),
           _line(4, room=5, active=NAIL, stage=4, coins=9)]
    a = arrivals.arrival(run, 4)
    assert (a["items"], a["active"], a["unknown"], a["n_items"]) == ([BELT], NAIL, 1, 3)
    assert (a["health"], a["coins"], a["stage"]) == (7, 7, 4)
    assert arrivals.arrival(run, 5) is None
    assert "1 of 9 runs got to stage 4" in "\n".join(arrivals.table([a], 9, 4))
