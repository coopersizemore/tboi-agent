"""The route planner on random floors (tests/floor_sim.py): he always gets down when he can."""

import pytest

from tests.floor_sim import Floor, walk

# (seed, strategy layer, no time left, teleports): floors the planner once got wrong.
FOUND = {
    "the only door on failed once, he stood still for good": (1, True, False, True),
    "the same without the strategy layer": (1, False, False, True),
    "the door back to the cleared boss room failed": (90, True, False, True),
    "errands and a failed door took turns": (30, True, False, True),
    "the same around a boss room without trapdoor": (1313, True, False, False),
    "teleported, he knew the boss room but no way to it": (63, True, False, True),
    "the door from a Labyrinth's first boss to the second failed": (66, True, False, True),
    "a secret room opened from a special room only": (2604, True, False, True),
    "from the first boss room to the room next to it and back": (20, True, True, True),
    "the same, with the failed door retried from that room": (2085, True, False, True),
}


@pytest.mark.parametrize("floor", [
    *(pytest.param(f, id=why) for why, f in FOUND.items()),
    *((seed, seed % 4 > 0, seed % 2 > 0, True) for seed in range(300, 316))])
def test_he_gets_down_if_there_is_a_way(floor):
    f = Floor(floor[0], abilities=floor[1], late=floor[2], teleports=floor[3])
    went_wrong = walk(f)
    assert not went_wrong, "\n".join([f.name, went_wrong, *f.log[-12:]])


@pytest.mark.parametrize("seed", range(400, 416))
def test_he_gets_down_when_he_weighs_exploring(seed):
    f = Floor(seed, weigh=True)
    went_wrong = walk(f)
    assert not went_wrong, "\n".join([f.name, went_wrong, *f.log[-12:]])
