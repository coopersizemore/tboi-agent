"""Evaluate exported policies in the sim (the sim half of the M4 sim/real ranking check).

    python -m train.sim_eval runs/m3-first-v7 runs/ppo-first          # WSL2/Linux (JAX)
    python -m train.sim_eval runs/ppo-first/best.npz --rooms 2048 --set sim.n_enemies=[1,2]

Each policy plays the first episode of the same `--rooms` fixed sim rooms, greedily,
and gets the room-suite measures: clear rate, hits per room, deaths. Policies
from BC and PPO are compared on the same rooms. Compare the ranking with the
real-game room suite (`eval.aggregate`); sim numbers alone decide nothing.

`--sequence N` plays runs of N rooms from 3 hearts instead, health carried over (task T2):
rooms cleared per run, deaths, hits per room, with the settings of ppo-seq.toml (120 s a
room, as in the game; up to 2026-12-23 it was 60 s). Saved to eval/sim_evals/sequences/.

The table is also saved to eval/sim_evals/<timestamp>.json (with the commit,
rooms, seed and overrides); `python -m eval.ledger` ranks the latest one against
the real-game results (`--no-save` to skip).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from agent import policy_net as net
from tools.provenance import git_info
from train.ppo import DEFAULT_CONFIG, load_config, sim_config

SEQ_CONFIG = DEFAULT_CONFIG.with_name("ppo-seq.toml")     # sequences: 120 s a room, not 60
OUT_DIR = Path(__file__).resolve().parents[1] / "eval" / "sim_evals"


def policy_file(p: Path) -> Path:
    return p / "policy.npz" if p.is_dir() else p


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Evaluate policies in the JAX sim")
    ap.add_argument("policies", nargs="+", type=Path, help="run dirs or .npz files")
    ap.add_argument("--rooms", type=int, default=1024, help="fixed sim rooms per policy")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--set", action="append", default=[], metavar="sim.KEY=VALUE",
                    help="sim.config.SimConfig override (repeatable)")
    ap.add_argument("--sequence", type=int, default=0, metavar="N",
                    help="runs of N rooms from 3 hearts, health carried over (--rooms = runs)")
    ap.add_argument("--no-save", action="store_true",
                    help=f"don't write the table to {OUT_DIR.name}/<timestamp>.json")
    ap.add_argument("--json", type=Path, metavar="PATH",
                    help="also write the table to this file (the eval queue reads it)")
    args = ap.parse_args(argv)

    import jax
    import jax.numpy as jnp

    from train.ppo import make_eval, make_seq_eval
    sc = sim_config(load_config(SEQ_CONFIG if args.sequence else DEFAULT_CONFIG,
                                args.set)["sim"])
    if args.sequence:
        return sequences(args, sc, make_seq_eval)
    rows, names = [], []
    for p in args.policies:
        params, stats, arch, desc = net.load(policy_file(p))
        evaluate = make_eval(sc, arch, jax.tree.map(jnp.asarray, stats), args.rooms, args.seed)
        r = {k: float(v) for k, v in evaluate(jax.tree.map(jnp.asarray, params)).items()}
        rows.append((str(p), r))
        names.append(str(desc.get("meta", {}).get("name")
                         or policy_file(p).parent.name))
        print(f"{p}: clear {r['clear_rate']:.1%}  hits/room {r['hits_per_room']:.2f}  "
              f"deaths {r['death_rate']:.1%}  steps/room {r['steps_per_room']:.0f}  "
              f"wasted tears/room {r['blocked_per_room']:.1f}", flush=True)
    print(f"\n{args.rooms} sim rooms, seed {args.seed}, greedy\n")
    print("| policy | clear | hits/room | deaths | steps/room | wasted tears/room |\n"
          "|---|---|---|---|---|---|")
    for p, r in rows:
        print(f"| `{p}` | {r['clear_rate']:.1%} | {r['hits_per_room']:.2f} | "
              f"{r['death_rate']:.1%} | {r['steps_per_room']:.0f} | "
              f"{r['blocked_per_room']:.1f} |")
    if args.json:
        save(rows, names, args.rooms, args.seed, args.set, path=args.json)
    if not args.no_save:
        path = save(rows, names, args.rooms, args.seed, args.set)
        print(f"\nsaved {path}")


def sequences(args, sc, make_seq_eval) -> None:
    import jax
    import jax.numpy as jnp
    rows = []
    print("| policy | rooms cleared | finished | deaths | hits/room | steps/room | cut off |\n"
          "|---|---|---|---|---|---|---|")
    for p in args.policies:
        params, stats, arch, _ = net.load(policy_file(p))
        ev = make_seq_eval(sc, arch, jax.tree.map(jnp.asarray, stats), args.rooms, args.seed,
                           args.sequence, 900 * args.sequence)
        r = {k: float(v) for k, v in ev(jax.tree.map(jnp.asarray, params)).items()}
        rows.append((str(p), r))
        print(f"| `{p}` | {r['rooms_cleared']:.2f} of {args.sequence} | {r['finished']:.1%} | "
              f"{r['death_rate']:.1%} | {r['hits_per_room']:.2f} | {r['steps_per_room']:.0f} | "
              f"{r['cut_off']:.1%} |", flush=True)
    names = [policy_file(p).parent.name for p in args.policies]
    overrides = [*args.set, f"sequence={args.sequence}", f"max_steps={sc.max_steps}"]
    if args.json:
        save(rows, names, args.rooms, args.seed, overrides, path=args.json)
    if not args.no_save:
        path = save(rows, names, args.rooms, args.seed, overrides, OUT_DIR / "sequences")
        print(f"\nsaved {path}")


def save(rows: list[tuple[str, dict]], names: list[str], rooms: int, seed: int,
         overrides: list[str], out_dir: Path = OUT_DIR, path: Path | None = None) -> Path:
    """One JSON per sim_eval call: eval.ledger reads the latest. `path`: to that file instead."""
    path = path or out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "rooms": rooms, "seed": seed, "overrides": overrides, "git": git_info(),
        "policies": [{"path": p, "name": n, **r}
                     for (p, r), n in zip(rows, names, strict=True)]}, indent=2),
        encoding="utf-8")
    return path


if __name__ == "__main__":
    main()
