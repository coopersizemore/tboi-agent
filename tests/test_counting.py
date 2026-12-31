"""eval/counting.py: a final boss killed is a win, and a boss room is one fight."""

from eval import budget as B
from eval import run_report as rr
from eval.counting import beat_final_boss, boss_fights, succeeded


def _row(outcome, stage, won=False):
    return {"outcome": outcome, "stage_reached": stage, "won": won}


def test_an_ignored_chest_on_the_last_stage_is_a_win():
    assert beat_final_boss(_row("chest_unopened", 11))
    assert beat_final_boss(_row("success", 10, won=True))
    # After Isaac or Satan the chest may have led on, and the row can't say.
    assert not beat_final_boss(_row("chest_unopened", 10))
    assert not beat_final_boss(_row("death", 11))
    # A floor suite's success is reaching a stage, not the end of the game.
    assert succeeded(_row("success", 3)) and not beat_final_boss(_row("success", 3))


def _boss_room(hp_in, cleared, boss="pin/0", stage=1, room=5):
    return rr.Visit(stage, room, 5, False, hp_in, clear_out=cleared, boss=boss, boss_hp=100)


def _run_with_revisits():
    r = rr.RunLog("A", stage=1, outcome="death")
    # In with 2 half hearts, out again twice, cleared on the third go.
    r.visits = [_boss_room(2, False), _boss_room(6, False), _boss_room(6, True),
                _boss_room(6, True, boss=""),        # walking back through it
                _boss_room(6, False, stage=2)]
    r.hits = [rr.RunHit(i, 1, "combat", "boss", "contact", "pin/0", 1.0) for i in (0, 2)]
    return r


def test_going_back_into_a_boss_room_is_the_same_fight():
    a, b = boss_fights(_run_with_revisits().visits)
    assert (a.won, a.hp_in, a.visits) == (True, 2, [0, 1, 2, 3])
    assert (b.stage, b.won) == (2, False)


def test_the_report_and_the_budget_count_a_boss_room_once():
    r = _run_with_revisits()
    measures = {m.name: m for m in rr.MEASURES if m.task in ("T3", "S5")}
    won, per_fight = measures["Boss fights won"], measures["Damage per boss fight"]
    assert (won.num(r), won.den(r)) == (1, 2)
    assert (per_fight.num(r), per_fight.den(r)) == (2.0, 2)
    assert B.measure([r]).row("boss").cand == 1.0
    text = "\n".join(rr._bosses(rr.Group(["x"], ["f"], [r], [])))
    assert "2 fights, 1 won." in text and "3 half hearts or less: 1/1 won" in text
