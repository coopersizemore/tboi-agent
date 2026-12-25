"""The page for reviewing choices blind (tools/review_page.py)."""

from __future__ import annotations

import json
import re

from tools.review_page import Words, card, kind_of, page, pick

STATE = {"stage": 2, "room": 5, "type": 1, "phase": "boss", "hearts": 5, "max_hearts": 6,
         "soul": 2, "coins": 1, "bombs": 0, "keys": 99, "active": 105}


def route(n, options, choice, reason="boss", **state):
    return {"t": "decision", "id": n, "kind": "route", "state": {**STATE, **state},
            "options": [*options, {"skill": "wait", "args": {}}], "choice": choice,
            "reason": reason, "run": "a run 1", "step": n}


BOSS = {"skill": "goto", "args": {"room": 9, "type": 5, "dist": 2, "clear": False}}
CURSE = {"skill": "goto", "cost": {"health": 2},
         "args": {"errand": "room", "room": 4, "dist": 1, "type": 10, "wanted": False}}
ON = [{"skill": "goto", "args": {"room": r, "type": 1, "dist": 1, "clear": False}} for r in (1, 2)]


def test_a_curse_room_is_a_question_of_its_own():
    cards = [card(d, Words()) for d in pick([route(1, [CURSE, BOSS], 1)], 100)]
    asked = next(c for c in cards if c["group"] == "Curse room")
    assert [b["text"][:5] for b in asked["buttons"]] == ["Go in", "Leave"]
    assert asked["his"] == 1 and asked["buttons"][0]["cost"] == "1 heart of health"


def test_plain_exploring_is_not_asked_about():
    assert kind_of(route(1, ON, 0, phase="save")) is None


def test_options_that_read_the_same_are_one_button():
    d = {**route(1, [*ON, BOSS], 2), "group": "way"}
    got = card(d, Words())
    assert len(got["buttons"]) == 3 and got["his"] == 1
    assert "2½ of 3 red hearts, 1 soul" in got["scene"] and "99 keys (golden)" in got["scene"]


def test_a_shop_shows_what_he_cannot_pay_too():
    offers = [{"what": "item", "id": 12, "price": 15, "value": 10},
              {"what": "heart", "id": 1, "price": 3, "red": 2, "soul": 0}]
    d = {**route(1, [], 0), "kind": "offer", "group": "shop",
         "options": [{"skill": "buy", "args": {"offer": 1}, "cost": {"coins": 3}},
                     {"skill": "leave", "args": {}}]}
    d["state"] = {**d["state"], "offers": offers}
    got = card(d, Words())
    assert "Out of his reach: Magic Mushroom (15 coins)" in got["scene"]
    text = page([got], "x")
    data = re.search(r"const Q=(.*?),KEY=", text, re.S)[1].replace("<\\/", "</")
    assert json.loads(data) == [got]
