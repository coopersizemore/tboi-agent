"""NumPy inference for an exported policy (SPEC §2.2: the Windows side never imports JAX).

    pol = NumpyPolicy.load("runs/bc-first/policy.npz")
    move, shoot = pol.act(obs)              # one encoder observation (bridge.encode)

The forward pass is `agent.policy_net.forward`, the same function the training
step jits, so exported weights compute what was trained.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from agent import policy_net as net
from bridge import schema as S


class NumpyPolicy:
    def __init__(self, params: dict, stats: dict, arch: net.Arch, descriptor: dict | None = None):
        self.params, self.stats, self.arch = params, stats, arch
        self.descriptor = descriptor or {}

    @classmethod
    def load(cls, path: Path | str) -> NumpyPolicy:
        return cls(*net.load(path))

    def logits(self, obs_batch: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
        """Batched obs (leading axis) -> (move_logits, shoot_logits)."""
        return net.forward(self.params, self.stats, obs_batch, self.arch, np)

    def probs(self, obs: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
        """One observation -> (move probs (9,), shoot probs (5,))."""
        lm, ls = self.logits(batch_of_one(obs))
        return _softmax(lm[0]), _softmax(ls[0])

    def act(self, obs: dict[str, np.ndarray], rng: np.random.Generator | None = None
            ) -> tuple[int, int]:
        """Greedy (argmax) action, or sampled when `rng` is given."""
        pm, ps = self.probs(obs)
        if rng is None:
            return int(pm.argmax()), int(ps.argmax())
        return int(rng.choice(S.N_MOVE, p=pm)), int(rng.choice(S.N_SHOOT, p=ps))


def batch_of_one(obs: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    return {k: np.asarray(obs[k], dtype)[None] for k, (_, dtype) in S.OBS_SPEC.items()}


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()
