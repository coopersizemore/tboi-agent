"""eval/full_clear.py on hand-built logs."""

import gzip
import json

from eval import full_clear, run_report
from tests.test_run_report import FLY, Log, _npc

BOSS, SHOP, TREASURE = 5, 2, 4


def _log(first="game_started"):
    log = Log()
    if first:
        log.start("AAAA AAAA")

    def stay(room, hp, doors=(), items=0, **kw):
        log.step(n=2, room=room, hp=hp, **kw)
        for r in log.recs[-4:]:
            if r["msg"]["t"] == "obs":
                r["msg"]["room"]["doors"] = [{"target_type": t} for t in doors]
                r["msg"]["player"]["n_items"] = items
    fly = [_npc(FLY)]
    stay(1, 6, (1, SHOP), clear=True)
    stay(2, 6, (1, TREASURE, BOSS), npcs=fly)       # now he knows all three
    log.hit()                                       # ... but he is in this one already
    stay(2, 5, clear=True)
    stay(3, 5, npcs=fly)                            # extra
    log.hit(amount=2.0)
    stay(3, 3, clear=True)
    stay(3, 4, items=1, clear=True)
    stay(2, 4, items=1, clear=True)                 # back
    stay(4, 4, items=2, rtype=TREASURE, clear=True)
    stay(5, 4, items=2, rtype=BOSS, npcs=fly)
    log.hit()
    stay(5, 3, items=2, rtype=BOSS, clear=True)
    stay(9, 3, (1, BOSS), items=2, stage=2, npcs=fly)       # not all three here
    log.hit(amount=3.0)
    return log


def test_counts_only_rooms_entered_after_he_knew_all_three():
    run = run_report.walk_run(_log().recs)
    floor, = full_clear.floors(run, died=True)
    assert (floor.stage, floor.hp, floor.hp_boss, floor.died) == (1, 5, 4, "")
    assert dict(floor.extra) == {"rooms": 1, "lost": 2, "spent": 0, "gained": 1, "items": 1}
    assert floor.back["rooms"] == 1 and not floor.back["lost"]
    assert run_report.RunLog.from_json(json.loads(json.dumps(run.to_json()))).visits == run.visits


def test_reads_a_session_that_joined_a_run_already_going(tmp_path, capsys):
    with gzip.open(tmp_path / "raw.jsonl.gz", "wt", encoding="utf-8") as f:
        f.write("".join(json.dumps(r) + "\n" for r in _log(first=None).recs))
    full_clear.main([str(tmp_path)])
    assert "1 of 2 floors" in capsys.readouterr().out
