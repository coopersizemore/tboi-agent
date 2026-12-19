"""Run the scripted agent in the real game.

    python -m agent.run --task walk     # navigation only, in the current room
    python -m agent.run --task fight    # combat only (spawn enemies from the terminal)
    python -m agent.run --task play     # the whole floor
    python -m agent.run --task fight --policy runs/<run>/policy.npz   # a trained fighter

In-game hotkeys (no alt-tab needed; the current state is drawn on screen):
    F5   toggle mode: record (you play) / control (the agent plays)
    F6   task walk     F7   task fight     F8   task play

Or type into the terminal while it runs:
    task walk|fight|play     switch task
    mode [record|control]    no argument toggles
    quit
    <anything else>          a game console command (e.g. `spawn 10.0.0`)

Sessions are logged to data/agent/<timestamp>/ like recorded demos.
"""

from __future__ import annotations

import argparse

from agent.controller import TASKS, AgentController
from agent.policy_combat import add_policy_args, combat_from_args
from bridge import schema as S
from bridge.server import serve


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run the scripted Isaac agent")
    p.add_argument("--task", choices=TASKS, default="play")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--mode", choices=("record", "control"), default="control")
    p.add_argument("--out", default="data/agent", help="session root directory")
    p.add_argument("--no-log", action="store_true")
    p.add_argument("--seed", type=int, default=0)
    add_policy_args(p)
    args = p.parse_args(argv)
    args.delay_ms = 0.0
    serve(args, AgentController(args.task, seed=args.seed,
                                combat=combat_from_args(args, args.seed)))


if __name__ == "__main__":
    main()
