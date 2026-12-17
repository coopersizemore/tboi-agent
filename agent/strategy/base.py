"""Interface every high-level strategy implements (scripted now, LLM in M7)."""

from __future__ import annotations

from typing import Protocol

from agent.room_controller import Goal
from agent.world import World


class Strategy(Protocol):
    def reset(self) -> None:
        """Forget everything (new run)."""

    def goal(self, world: World, step: int) -> Goal:
        """What the room controller should do in the current room."""

    def report(self, event: str, world: World, goal: Goal) -> None:
        """Feedback from the room controller (door_failed, no_trapdoor, ...)."""
