"""What health is worth (agent/health_value.py)."""

from __future__ import annotations

import pytest

from agent.health_value import HealthValue, damage

M = HealthValue.load()


def _s(hearts=6, max_hearts=6, soul=0):
    return {"hearts": hearts, "max_hearts": max_hearts, "soul": soul, "bone": 0}


def test_a_heart_is_worth_more_as_the_run_goes_on_and_jumps_at_stage_7():
    bases = [M.base(stage) for stage in range(1, 14)]
    assert bases == sorted(bases) and bases[0] == 1.0 and bases[6] == 5.0
    assert bases[6] - bases[5] > 3 * (bases[5] - bases[4])
    assert bases[12] == bases[10]                    # the last goes for all after it


def test_the_last_heart_is_the_dearest():
    hearts = [M.worth(2 * n, 1) - M.worth(2 * n - 2, 1) for n in range(1, 9)]
    assert all(a >= b - 1e-9 for a, b in zip(hearts, hearts[1:], strict=False))
    assert hearts[0] >= 3 * M.base(1) and hearts[1] > M.base(1) < hearts[2]
    assert hearts[3] == pytest.approx(M.base(1)) and hearts[7] < M.base(1)


def test_gains_and_losses_are_the_same_price():
    a, b = _s(8, 8, 4), _s(4, 6, 0)
    assert M.cost(a, b, 3) == pytest.approx(-M.cost(b, a, 3))


def test_what_hearts_cannot_give_back_costs_more():
    full = _s(8, 8)
    red = M.cost(full, _s(6, 8), 1)
    assert M.cost(full, _s(6, 6), 1) > red           # a container
    assert M.cost(_s(6, 6, 2), _s(6, 6, 0), 1) > red  # a soul heart


def test_hearts_lying_around_make_a_loss_cheaper():
    s = _s(8, 8)
    dear, cheap = M.damage_cost(s, 2, 3), M.damage_cost(s, 2, 3, around=2)
    assert cheap == pytest.approx(dear * M.conf["hearts"]["transient"])
    assert cheap < M.damage_cost(s, 2, 3, around=1) < dear


def test_damage_takes_soul_hearts_first():
    assert damage(_s(6, 6, 1), 2) == _s(5, 6, 0)


def test_limits():
    assert not M.keeps(_s(2, 6), _s(1, 6))           # less than a heart in all
    assert not M.keeps(_s(2, 2, 6), _s(0, 0, 6), 7)  # the red heart stays ...
    assert M.keeps(_s(2, 2, 6), _s(0, 0, 6), 8)      # ... unless this is very good
    assert not M.keeps(_s(2, 2, 5), _s(0, 0, 5), 10)
