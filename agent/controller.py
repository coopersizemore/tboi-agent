"""The scripted agent: world model + strategy + room controller + combat (SPEC §2).

Tasks, for testing one layer at a time in the real game:
    walk   wander between random floor tiles of the current room (navigation only)
    fight  stay in the room and fight whatever is there (combat only)
    play   the full stack: explore the floor, fight, collect, take the trapdoor
"""

from __future__ import annotations

import random
from collections import Counter

from agent.damage import DamageLog
from agent.room_controller import Goal, ItemPolicy, RoomController
from agent.strategy.options import Chooser, Decider
from agent.strategy.rules import RulesChooser, ValueChooser
from agent.strategy.scripted import ScriptedStrategy
from agent.use_items import ItemUser
from agent.world import World
from bridge.server import Controller

TASKS = ("walk", "fight", "play")


class AgentController(Controller):
    HOTKEYS = {"F6": "task walk", "F7": "task fight", "F8": "task play"}

    def __init__(self, task: str = "play", policy: ItemPolicy | None = None, seed: int = 0,
                 combat=None, abilities: bool = True, chooser: Chooser | None = None,
                 weigh_explore: bool = False):
        """`combat`: the low level (default: the scripted BaselineCombat; a trained
        policy is `agent.policy_combat.PolicyCombat`).
        `abilities`: use bombs, active items, cards and pills, and run errands for hearts,
        tinted rocks and secret rooms. Off in room evals, which measure the fighter.
        `chooser`: who makes the strategic choices (default: today's rules).
        `weigh_explore`: whether to see the rest of a floor is weighed room by room
        (agent/exploring.py). Needs the abilities."""
        if task not in TASKS:
            raise ValueError(task)
        self.task = task
        self.policy = policy or ItemPolicy.load()
        self.rng = random.Random(seed)
        self.world = World()
        self.abilities = abilities
        self.weigh_explore = weigh_explore and abilities
        use = ItemUser() if abilities else None
        self.decider = Decider(chooser or (ValueChooser() if use else RulesChooser()))
        self.room = RoomController(self.policy, seed, combat=combat, use=use,
                                   decider=self.decider)
        self.strategy = ScriptedStrategy(self.policy.allowed_rooms,
                                         self.policy if abilities else None, self.decider,
                                         weigh_explore=weigh_explore)
        # Items that charge (agent/release.py): comes with the fighter, opt-in.
        self.release = getattr(self.room.combat, "release", None)
        self.reset()

    def reset(self) -> None:
        self.world.reset()
        self.room.reset_run()
        self.strategy.reset()
        self.decider.reset()
        if self.release is not None:
            self.release.reset()
        self.damage = DamageLog()
        self.events: Counter = Counter()
        self.rooms_entered = 0
        self.mode = "idle"
        self.tier = "mid"
        self.dodged: list[int] | None = None       # [wanted, played] when a walk was steered
        self.goal = Goal()
        self._walk_tile: tuple[int, int] | None = None
        self._press: str | None = None

    # ------------------------------------------------------------------ Controller

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        w = self.world
        w.update(msg)
        self._press = None
        left = self.room.rewound(w, step)
        if left is not None:                       # Glowing Hourglass
            w.rewind(left)
            self.strategy.rewound(left)
        if not w.grid_ok:
            return 0, 0
        self.goal = self._goal(step)
        out = self.room.act(w, self.goal, step)
        if out.event:
            self.events[out.event] += 1
            self.strategy.report(out.event, w, self.goal)
            if out.event in ("arrived", "no_path") and self.task == "walk":
                self._walk_tile = None
        self.mode, self.tier, self._press = out.mode, out.tier, out.press
        self.dodged = None if out.wanted is None else [out.wanted, out.move]
        shoot = out.shoot
        if self.release is not None:
            shoot = self.release.steer(w, shoot, fighting=out.tier == "low")
        return out.move, shoot

    def presses(self) -> list[str]:
        return [self._press] if self._press else []

    def decisions(self) -> list[dict]:
        return self.decider.drain()

    def observe(self, msg: dict) -> None:
        """Record mode (the human plays): keep watching, so F5 can hand over mid-room.
        The mod sends the room grid only on entry; without this the agent never saw it
        and idled after a takeover."""
        self.world.update(msg)

    def on_encoded(self, obs: dict) -> None:
        self.room.combat.observe(obs)

    @property
    def low_level(self) -> str:
        """Which fighter plays: "scripted", or the trained policy's run name."""
        return getattr(self.room.combat, "name", "scripted")

    def on_event(self, msg: dict) -> None:
        name = msg.get("name")
        if name == "damage":
            self.damage.record(msg, self.tier, self.world.room_type)
        elif name == "game_started" and not msg.get("continued"):
            self.reset()
        elif name == "new_room":
            self.rooms_entered += 1

    def user_command(self, line: str) -> bool:
        head, _, rest = line.partition(" ")
        if head != "task":
            return False
        if rest in TASKS:
            self.task = rest
            self._walk_tile = None
            print(f"task -> {rest}")
        else:
            print(f"usage: task {'|'.join(TASKS)}")
        return True

    def status(self) -> str:
        hits = ",".join(f"{k}:{v}" for k, v in sorted(self.damage.hits.items())) or "0"
        s = f"{self.task}/{self.mode} room {self.world.room_id} hits {hits}"
        if self.low_level != "scripted":
            s = f"[{self.low_level}] " + s
        if self.goal.kind == "door":
            s += f" -> door {self.goal.slot} (room {self.goal.target_room})"
        elif self.goal.kind != "idle":
            s += f" -> {self.goal.kind}"
        if self.goal.why:
            s += f" for {self.goal.why}"
        notable = {k: v for k, v in self.room.counts.items() if v}
        if notable:
            s += " | " + ",".join(f"{k}:{v}" for k, v in sorted(notable.items()))
        return s

    def debug(self) -> dict:
        d = {"task": self.task, "mode": self.mode, "tier": self.tier, "goal": self.goal.kind,
             "room": self.world.room_id}
        if self.goal.kind == "door":
            d["slot"], d["to"] = self.goal.slot, self.goal.target_room
        if self.goal.why:
            d["why"] = self.goal.why
        if self.goal.aim is not None:
            d["aim"] = list(self.goal.aim)
        if self.dodged is not None:
            d["dodge"] = self.dodged
        cd = self.room.combat.debug
        if self.low_level != "scripted":
            d["low"] = self.low_level
            if self.mode in ("combat", "wait"):
                d["p"] = [round(getattr(cd, k, 0.0), 2) for k in ("p_move", "p_shoot")]
                d.update(getattr(cd, "extra", None) or {})   # e.g. "shield": [policy, played]
        if self.release is not None:
            d.update(self.release.debug)                     # "charge", "release", "hold"
        if self.mode in ("combat", "wait") and cd.goal is not None:
            d["spot"] = [round(cd.goal[0]), round(cd.goal[1])]
            if cd.target is not None:
                d["target"] = [cd.target.type, round(cd.target.x), round(cd.target.y)]
        return d

    # ------------------------------------------------------------------ goals

    def _goal(self, step: int) -> Goal:
        if self.task == "play":
            return self.strategy.goal(self.world, step)
        if self.task == "fight":
            return Goal()
        g = self.world.grid
        if self._walk_tile is None or not g.walkable(*self._walk_tile):
            tiles = [(c, r) for r in range(g.h) for c in range(g.w) if g.walkable(c, r)
                     and not g.has(c, r, "door_open")]
            self._walk_tile = self.rng.choice(tiles) if tiles else None
        return Goal("tile", tile=self._walk_tile) if self._walk_tile else Goal()
