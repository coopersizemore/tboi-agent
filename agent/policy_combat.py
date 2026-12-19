"""A trained policy as the live low level (SPEC §16 M3: `PolicyCombat` replaces `BaselineCombat`).

The room controller asks its `combat` for a move and shot in COMBAT mode, and
for a move in WAIT mode, exactly the steps the BC dataset trains on. Everything
else (navigation, pickups, doors, the combat-stall watchdog, the floor strategy)
stays scripted and shared with the baseline, so an eval compares fighters only.

The policy reads the encoder's observation, not the `World`: the bridge encodes
every `obs` message (with the previous step's action, as in the demos) and
hands it over through `Controller.on_encoded` -> `AgentController` ->
`observe()` here, before `act()` is called for that step.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent.baseline_combat import CombatDebug
from agent.policy_numpy import NumpyPolicy
from agent.world import World


@dataclass
class PolicyDebug(CombatDebug):
    """CombatDebug's fields (left empty: the policy has no target or firing spot)
    plus the policy's confidence in what it chose."""
    p_move: float = 0.0
    p_shoot: float = 0.0
    extra: dict = field(default_factory=dict)


class PolicyCombat:
    def __init__(self, policy: NumpyPolicy, name: str = "policy", sample: bool = False,
                 seed: int = 0) -> None:
        self.policy = policy
        self.name = name
        self.sample = sample
        self.rng = np.random.default_rng(seed)
        self.obs: dict[str, np.ndarray] | None = None
        self.debug = PolicyDebug()
        self.steps = 0

    @classmethod
    def load(cls, path: Path | str, sample: bool = False, seed: int = 0) -> PolicyCombat:
        path = Path(path)
        pol = NumpyPolicy.load(path)
        name = str(pol.descriptor.get("meta", {}).get("name") or path.parent.name or path.stem)
        return cls(pol, name=name, sample=sample, seed=seed)

    def observe(self, obs: dict[str, np.ndarray]) -> None:
        self.obs = obs

    def reset(self) -> None:
        """New room: nothing to forget (the policy keeps no memory between steps)."""

    def act(self, world: World) -> tuple[int, int]:
        if self.obs is None:          # no encoded observation yet (shouldn't happen live)
            return 0, 0
        pm, ps = self.policy.probs(self.obs)
        if self.sample:
            move = int(self.rng.choice(len(pm), p=pm))
            shoot = int(self.rng.choice(len(ps), p=ps))
        else:
            move, shoot = int(pm.argmax()), int(ps.argmax())
        self.steps += 1
        self.debug = PolicyDebug(p_move=float(pm[move]), p_shoot=float(ps[shoot]))
        return move, shoot


# --------------------------------------------------------------------------- CLI

def add_policy_args(parser) -> None:
    """`--policy` / `--sample` for agent.run and the eval runners."""
    parser.add_argument("--policy", default=None, metavar="POLICY_NPZ",
                        help="fight with a trained policy (runs/<run>/policy.npz, or the run "
                             "dir) instead of the scripted combat bot")
    parser.add_argument("--sample", action="store_true",
                        help="with --policy: sample actions from the policy's probabilities "
                             "instead of taking the most likely one")


def combat_from_args(args, seed: int = 0) -> PolicyCombat | None:
    if not getattr(args, "policy", None):
        if getattr(args, "sample", False):
            raise SystemExit("--sample needs --policy")
        return None
    path = Path(args.policy)
    if path.is_dir():
        path = path / "policy.npz"
    if not path.exists():
        raise SystemExit(f"no policy at {path}: train one with train.bc (in WSL)")
    combat = PolicyCombat.load(path, sample=args.sample, seed=seed)
    print(f"low level: policy {combat.name} ({path}, {'sampled' if args.sample else 'greedy'})")
    return combat
