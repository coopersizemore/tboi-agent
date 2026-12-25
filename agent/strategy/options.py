"""Decisions as menus: what could be done, who picks, and the log of it (SPEC §10, TASKS S10).

The bot lists the legal options (`Decision`), a `Chooser` picks one by its number, and the
bot carries it out. A chooser sees only the `Decision`, never the world, so every chooser
(today's rules, the planner, a possible LLM) works from the same menu and can't pick
something illegal, and a logged decision can be put to another one later
(tools/decisions.py). The menu holds only what a player could know.

Kinds of decision, and the skills on their menus:
    route     goto | trapdoor | beam | climb | bomb | open | reach | unlock | play | tap | wait
              what next, errands included
    pedestal  take | reroll | spin | leave         one pedestal in a cleared room
    offer     buy | reroll | spin | leave          what has a price in this room
    use       use | hold                           the active item, card or pill
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class Option:
    skill: str
    args: dict = field(default_factory=dict)
    cost: dict[str, float] = field(default_factory=dict)    # bombs, keys, ...
    gain: dict[str, float] = field(default_factory=dict)    # e.g. {"heal": 2}
    plan: Any = field(default=None, compare=False, repr=False)   # how to do it (not logged)

    def to_json(self) -> dict:
        out: dict = {"skill": self.skill, "args": self.args}
        if self.cost:
            out["cost"] = self.cost
        if self.gain:
            out["gain"] = self.gain
        return out


@dataclass
class Decision:
    kind: str
    state: dict                     # what the choice may depend on besides the options
    options: list[Option]

    def to_json(self) -> dict:
        return {"kind": self.kind, "state": self.state,
                "options": [o.to_json() for o in self.options]}

    @classmethod
    def from_json(cls, d: dict) -> Decision:
        return cls(d["kind"], d["state"],
                   [Option(o["skill"], o["args"], o.get("cost", {}), o.get("gain", {}))
                    for o in d["options"]])


class Chooser(Protocol):
    name: str

    def choose(self, d: Decision) -> tuple[int, str]:
        """(index into d.options, reason). Must depend on `d` alone: it is asked again only
        when `d` changes. May set `scores` (one number per option) to have them logged."""


@dataclass
class _Made:
    id: int
    decision: Decision
    index: int
    reason: str
    logged: bool = False


class Decider:
    """Puts decisions to the chooser, and keeps the log lines until they are taken."""

    def __init__(self, chooser: Chooser) -> None:
        self.chooser = chooser
        # A session drains this every step; without one, only the latest are kept.
        self.lines: deque[dict] = deque(maxlen=1000)
        self.count = 0
        self.reset()

    def reset(self) -> None:
        """A new run. Log lines not taken yet stay."""
        self.made: dict[tuple, _Made] = {}          # subject -> the last one about it

    def ask(self, d: Decision, *subject, log: bool = True) -> tuple[Option, str]:
        """The chosen option and the reason. `subject` tells decisions of a kind apart (which
        pedestal). `log=False`: only log it if the choice is a new one."""
        if len(d.options) == 1:
            return d.options[0], "only option"
        key = (d.kind, *subject)
        last = self.made.get(key)
        if last is not None and last.decision == d:
            if log and not last.logged:
                self._log(last, None)
            return d.options[last.index], last.reason     # d's own: its plans are current
        index, reason = self.chooser.choose(d)
        scores = getattr(self.chooser, "scores", None)
        if not 0 <= index < len(d.options):
            index, reason = len(d.options) - 1, f"no option {index}"   # last: wait, leave, hold
        new = _Made(self.count, d, index, reason)
        self.count += 1
        if log or last is None or _differs(last.decision.options[last.index], d.options[index]):
            self._log(new, scores)
        self.made[key] = new
        return d.options[index], reason

    def _log(self, m: _Made, scores) -> None:
        m.logged = True
        line = {"t": "decision", "id": m.id, "chooser": self.chooser.name,
                **m.decision.to_json(), "choice": m.index, "reason": m.reason}
        if scores is not None:
            line["scores"] = list(scores)
        self.lines.append(line)

    def outcome(self, kind: str, event: str) -> None:
        """What came of the last choice of this kind."""
        m = self.made.get((kind,))
        if m is not None and m.logged:
            self.lines.append({"t": "outcome", "id": m.id, "event": event})

    def drain(self) -> list[dict]:
        out = list(self.lines)
        self.lines.clear()
        return out


def _differs(a: Option, b: Option) -> bool:
    return (a.skill, a.args) != (b.skill, b.args)
