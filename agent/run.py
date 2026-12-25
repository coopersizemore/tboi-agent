"""Run the scripted agent in the real game.

    python -m agent.run --task walk     # navigation only, in the current room
    python -m agent.run --task fight    # combat only (spawn enemies from the terminal)
    python -m agent.run --task play     # the whole floor
    python -m agent.run --task fight --policy runs/<run>/policy.npz   # a trained fighter
    python -m agent.run --task play --policy runs/<run> --takeover   # DAgger: your keys override

In-game hotkeys (no alt-tab needed; the current state is drawn on screen):
    F5   toggle mode: record (you play) / control (the agent plays)
    F6   task walk     F7   task fight     F8   task play

Or type into the terminal while it runs:
    task walk|fight|play     switch task
    mode [record|control]    no argument toggles
    quit
    <anything else>          a game console command (e.g. `spawn 10.0.0`)

Sessions are logged to data/agent/<timestamp>-<fighter>-<task>/ like recorded demos; with
--takeover to data/takeover/<timestamp>/ (corrections for train.dataset).
Never take over on eval seeds: the bridge warns when a run starts on one.
"""

from __future__ import annotations

import argparse

from agent.controller import TASKS, AgentController
from agent.policy_combat import add_policy_args, combat_from_args
from bridge import schema as S
from bridge.games import CHOICES, game_port
from bridge.server import eval_seeds, serve
from tools.names import label


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run the scripted Isaac agent")
    p.add_argument("--task", choices=TASKS, default="play")
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--game", dest="port", type=game_port, default=argparse.SUPPRESS,
                   metavar=CHOICES, help="which open copy of the game (docs/several-games.md)")
    p.add_argument("--mode", choices=("record", "control"), default="control")
    p.add_argument("--out", default=None,
                   help="session root (default data/agent; data/takeover with --takeover)")
    p.add_argument("--takeover", action="store_true",
                   help="DAgger: any move/shoot key you press overrides the agent; those "
                        "steps are logged as corrections (also `takeover on|off` in the terminal)")
    p.add_argument("--no-log", action="store_true")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--no-abilities", action="store_true",
                   help="no bombs, active items, cards, pills or errands")
    p.add_argument("--weigh-explore", action="store_true",
                   help="see the rest of a floor only while a room is worth its health "
                        "(agent/exploring.py), not with 3+ hearts")
    add_policy_args(p)
    args = p.parse_args(argv)
    if args.weigh_explore and args.no_abilities:
        p.error("--weigh-explore is part of the abilities")
    args.delay_ms = 0.0
    if args.out is None:
        args.out = "data/takeover" if args.takeover else "data/agent"
    agent = AgentController(args.task, seed=args.seed, combat=combat_from_args(args, args.seed),
                            abilities=not args.no_abilities, weigh_explore=args.weigh_explore,
                            finish=True)
    args.session_label = label(
        agent.low_level + ("-no-abilities" if args.no_abilities else "")
        + ("-weigh-explore" if args.weigh_explore else ""), args.task)
    serve(args, agent,
          guard_seeds=eval_seeds() if args.takeover else None)


if __name__ == "__main__":
    main()
