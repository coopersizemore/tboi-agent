"""Evaluate exported policies in the sim (the sim half of the M4 sim/real ranking check).

    python -m train.sim_eval runs/m3-first-v6 runs/ppo-first          # WSL2/Linux (JAX)
    python -m train.sim_eval runs/ppo-first/best.npz --rooms 2048 --set sim.n_enemies=[1,2]

Each policy plays the first episode of the same `--rooms` fixed sim rooms, greedily,
and gets the room-suite measures: clear rate, hits per room, deaths. Policies
from BC and PPO are compared on the same rooms. Compare the ranking with the
real-game room suite (`eval.aggregate`); sim numbers alone decide nothing.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from agent import policy_net as net
from train.ppo import load_config, sim_config


def policy_file(p: Path) -> Path:
    return p / "policy.npz" if p.is_dir() else p


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Evaluate policies in the JAX sim")
    ap.add_argument("policies", nargs="+", type=Path, help="run dirs or .npz files")
    ap.add_argument("--rooms", type=int, default=1024, help="fixed sim rooms per policy")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--set", action="append", default=[], metavar="sim.KEY=VALUE",
                    help="sim.config.SimConfig override (repeatable)")
    args = ap.parse_args(argv)

    import jax
    import jax.numpy as jnp

    from train.ppo import make_eval
    sc = sim_config(load_config(overrides=args.set)["sim"])
    rows = []
    for p in args.policies:
        params, stats, arch, desc = net.load(policy_file(p))
        evaluate = make_eval(sc, arch, jax.tree.map(jnp.asarray, stats), args.rooms, args.seed)
        r = {k: float(v) for k, v in evaluate(jax.tree.map(jnp.asarray, params)).items()}
        rows.append((str(p), r))
        print(f"{p}: clear {r['clear_rate']:.1%}  hits/room {r['hits_per_room']:.2f}  "
              f"deaths {r['death_rate']:.1%}  steps/room {r['steps_per_room']:.0f}", flush=True)
    print(f"\n{args.rooms} sim rooms, seed {args.seed}, greedy\n")
    print("| policy | clear | hits/room | deaths | steps/room |\n|---|---|---|---|---|")
    for p, r in rows:
        print(f"| `{p}` | {r['clear_rate']:.1%} | {r['hits_per_room']:.2f} | "
              f"{r['death_rate']:.1%} | {r['steps_per_room']:.0f} |")


if __name__ == "__main__":
    main()
