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

from agent import shield as SH
from agent.baseline_combat import CombatDebug
from agent.beams import BeamReflex
from agent.policy_numpy import NumpyPolicy
from agent.release import ChargeRelease
from agent.standoff import Standoff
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
                 seed: int = 0, shield: SH.ShieldConfig | None = None,
                 beams: bool = False, release: bool = False, standoff: bool = False) -> None:
        self.policy = policy
        self.shield = shield               # agent/shield.py: veto moves into predicted hits
        self.beams = BeamReflex() if beams else None   # agent/beams.py: off a charging beam's line
        # agent/standoff.py: no last shot at what explodes while he stands beside it
        self.standoff = Standoff() if standoff else None
        # agent/release.py, applied by AgentController to whatever is played in the end.
        self.release = ChargeRelease() if release else None
        self.vetoes = 0
        self.name = (name + ("-shield" if shield is not None else "")
                     + ("-beams" if beams else "") + ("-standoff" if standoff else "")
                     + ("-release" if release else ""))
        self.sample = sample
        self.rng = np.random.default_rng(seed)
        self.obs: dict[str, np.ndarray] | None = None
        self.debug = PolicyDebug()
        self.steps = 0

    @classmethod
    def load(cls, path: Path | str, sample: bool = False, seed: int = 0,
             shield: SH.ShieldConfig | None = None, beams: bool = False,
             release: bool = False, standoff: bool = False) -> PolicyCombat:
        path = Path(path)
        pol = NumpyPolicy.load(path)
        name = str(pol.descriptor.get("meta", {}).get("name") or path.parent.name or path.stem)
        return cls(pol, name=name, sample=sample, seed=seed, shield=shield, beams=beams,
                   release=release, standoff=standoff)

    def observe(self, obs: dict[str, np.ndarray]) -> None:
        self.obs = obs

    def reset(self) -> None:
        """New room: only the scripts behind the policy remember anything."""
        if self.beams is not None:
            self.beams.reset()
        if self.standoff is not None:
            self.standoff.reset()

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
        if self.shield is not None and world.raw.get("player"):
            safe, vetoed, _ = SH.choose(world.raw, move, self.shield)
            if vetoed:
                self.vetoes += 1
                self.debug.extra = {"shield": [move, safe]}   # policy's move -> played
                move = safe
        if self.beams is not None and world.raw.get("player"):
            clear = self.beams.steer(world, move)
            if clear != move:
                self.vetoes += 1
                self.debug.extra = {**self.debug.extra, "beams": [move, clear]}
                move = clear
        if self.standoff is not None and world.raw.get("player"):
            new = self.standoff.steer(world, move, shoot)
            if new != (move, shoot):
                self.vetoes += 1
                self.debug.extra = {**self.debug.extra, "standoff": [move, shoot, *new]}
                move, shoot = new
        return move, shoot


# --------------------------------------------------------------------------- CLI

def add_policy_args(parser) -> None:
    """`--policy` / `--sample` for agent.run and the eval runners."""
    parser.add_argument("--policy", default=None, metavar="POLICY_NPZ",
                        help="fight with a trained policy (runs/<run>/policy.npz, or the run "
                             "dir; `default` or an id like v25: eval/fighters.toml) instead of the "
                             "scripted combat bot")
    parser.add_argument("--sample", action="store_true",
                        help="with --policy: sample actions from the policy's probabilities "
                             "instead of taking the most likely one")
    parser.add_argument("--shield", action="store_true",
                        help="with --policy: veto moves that run into a predicted shot or laser "
                             "hit (agent/shield.py, prototype); the fighter is named <run>-shield")
    parser.add_argument("--beams", action="store_true",
                        help="with --policy: step off the line of a beam that is being charged "
                             "(agent/beams.py); the fighter is named <run>-beams")
    parser.add_argument("--standoff", action="store_true",
                        help="with --policy: step back before the last shot at an enemy that "
                             "explodes (agent/standoff.py); the fighter is named <run>-standoff")
    parser.add_argument("--release", action="store_true",
                        help="with --policy: charge Maw of the Void, Montezuma's Revenge and Lil "
                             "Brimstone, and let go of fire when it pays (agent/release.py); the "
                             "fighter is named <run>-release")


def combat_from_args(args, seed: int = 0) -> PolicyCombat | None:
    if not getattr(args, "policy", None):
        if getattr(args, "sample", False):
            raise SystemExit("--sample needs --policy")
        if getattr(args, "shield", False):
            raise SystemExit("--shield needs --policy")
        if getattr(args, "beams", False):
            raise SystemExit("--beams needs --policy")
        if getattr(args, "standoff", False):
            raise SystemExit("--standoff needs --policy")
        if getattr(args, "release", False):
            raise SystemExit("--release needs --policy")
        return None
    from eval import fighters  # only a table of names; the agent needs no eval code
    for option in fighters.options(args.policy):
        setattr(args, option, True)
    path = Path(fighters.resolve(args.policy))
    if path.is_dir():
        path = path / "policy.npz"
    if not path.exists():
        raise SystemExit(f"no policy at {path}: train one with train.bc (in WSL)")
    shield = SH.ShieldConfig() if getattr(args, "shield", False) else None
    combat = PolicyCombat.load(path, sample=args.sample, seed=seed, shield=shield,
                               beams=getattr(args, "beams", False),
                               release=getattr(args, "release", False),
                               standoff=getattr(args, "standoff", False))
    print(f"low level: policy {combat.name} ({path}, {'sampled' if args.sample else 'greedy'}"
          f"{', shield ' + str(shield) if shield else ''}"
          f"{', beam reflex' if combat.beams else ''}"
          f"{', standoff' if combat.standoff else ''}"
          f"{', charge release' if combat.release else ''})")
    return combat
