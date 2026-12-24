"""Play fixed sim rooms with a policy and measure the fights as `eval.fights` does in logged
games (WSL2/Linux: JAX).

    python -m eval.sim_fights runs/ppo-v25-1200m/best.npz [--rooms 768] [--json sim.json]
    python -m eval.sim_fights runs/<run> --set sim.boss_dash_speed=[6,20]     # a trial range

The policy plays the first episode of each room greedily, by default with the game's limit of
120 s a room. `step` doesn't say what hit him, so both updates of a step are worked out again
with the same random keys and each hit is put down to what touched him. Differences from the
logs: a shot's shooter is the nearest enemy (the sim doesn't store it), a fireplace counts as
"other", and a boss room is any room with a boss in it.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import time
from pathlib import Path

import numpy as np

from agent import policy_net as net
from agent.world import ROOM_BOSS
from eval.fights import Recorder, summary, table

CHUNK = 32                      # steps per trip to the GPU
# What `_causes` returns, by index; the first that applies wins.
CAUSE_ORDER = ("contact", "shot", "laser", "spikes", "creep", "other", "explosion")


def _causes(s0, s):
    """What touches him after one update (`s0` before it, `s` after): flags in CAUSE_ORDER,
    and the slot of the nearest enemy touching him."""
    import jax.numpy as jnp

    from sim import config as C
    from sim import env as E
    from sim import room as R
    d = jnp.linalg.norm(s.en_pos - s.pl_pos, axis=-1)
    touch = s.en_alive & E._tangible(s) & (d < s.en_radius + s.pl_radius)
    # A shot that hits is gone afterwards, but its slot keeps the position.
    was = s0.pr_alive | (s.pr_life == C.PROJ_LIFE - 1)
    c, r = R.tile_of(s.pr_pos)
    shot = (was & ~s.pr_boom & (s.pr_life > 0) & ~R.solid_at(R.solid_masks(s0.tiles)[2], c, r)
            & (jnp.linalg.norm(s.pr_pos - s.pl_pos, axis=-1) < s.pr_radius + s.pl_radius))
    rel, a = s.pl_pos - s.lz_pos, jnp.deg2rad(s.lz_ang)
    u = jnp.stack([jnp.cos(a), jnp.sin(a)], -1)
    along = jnp.clip((rel * u).sum(-1), 0.0, s.lz_len)
    laser = ((s.lz_life > -1) & (s0.lz_alive | s.lz_alive)
             & (jnp.linalg.norm(rel - u * along[:, None], axis=-1) < s.lz_half + s.pl_radius))
    ax = jnp.abs(jnp.arange(s.tiles.shape[1])[None, :] * C.TILE - s.pl_pos[0])
    ay = jnp.abs(jnp.arange(s.tiles.shape[0])[:, None] * C.TILE - s.pl_pos[1])
    reach, inner = C.TILE / 2 + s.pl_radius + 1.0, C.TILE / 2 + s.pl_radius / 2
    fire = (s.tiles == C.FIRE) & (ax < reach) & (ay < reach)
    up = (s.tiles == C.SPIKES) | ((s.tiles == C.SPIKES_CYCLE)
                                  & C.spikes_up(s.frame - 1, s.frame0, s.spike_phase))
    spikes = up & (ax < inner) & (ay < inner)
    creep = E._on_creep(s) & (s.cr_kind == C.CREEP_DAMAGE)
    flags = jnp.stack([touch.any(), shot.any(), laser.any(), spikes.any(), creep.any(),
                       fire.any(), jnp.bool_(True)])
    return flags, jnp.argmin(jnp.where(touch, d, jnp.inf))


def make_chunk(sc, arch, stats, n_envs: int):
    """Jitted: CHUNK greedy steps -> (state, obs), per step: the state before it, whether the
    episode ended and how, and for both updates whether he was hit, by what and by whom."""
    import jax
    import jax.numpy as jnp

    from bridge import schema as S
    from sim import env as E
    from sim import room as R

    def one(s, a, key):
        s2, o, _, done, info = E.step(s, a, key, sc)
        pc, pr = R.tile_of(s.pl_pos)
        field = R.walk_field(~R.solid_masks(s.tiles)[0], pc, pr)
        hits, x = [], s
        for k in jax.random.split(key, S.DECISION_INTERVAL):
            x0 = x
            x, _, hit, _, _ = E._update(x0, a[0], a[1], k, sc, field)
            flags, who = _causes(x0, x)
            hits.append((hit, jnp.argmax(flags), who))
        hit, cause, who = (jnp.stack(v) for v in zip(*hits, strict=True))
        end = {k: info[k] for k in ("cleared", "dead", "timeout", "hits")}
        return s2, o, {"done": done, "hit": hit, "cause": cause, "who": who, **end}

    @jax.jit
    def chunk(params, s, o, key):
        def body(c, k):
            s, o = c
            lm, ls = net.forward(params, stats, o, arch, jnp)
            a = jnp.stack([lm.argmax(-1), ls.argmax(-1)], -1).astype(jnp.int32)
            s2, o2, out = jax.vmap(one)(s, a, jax.random.split(k, n_envs))
            return (s2, o2), (s, out)
        return jax.lax.scan(body, (s, o), jax.random.split(key, CHUNK))

    return chunk


def rollout(policy: Path, sc, rooms: int, seed: int) -> tuple[list[dict], dict]:
    """The recorded fights and how the rooms ended."""
    import jax
    import jax.numpy as jnp

    from sim.env import reset
    from sim.raw import to_raw
    from sim.state import State
    params, stats, arch, _ = net.load(policy)
    chunk = make_chunk(sc, arch, jax.tree.map(jnp.asarray, stats), rooms)
    params = jax.tree.map(jnp.asarray, params)
    s, o = jax.vmap(lambda k: reset(k, sc))(jax.random.split(jax.random.PRNGKey(seed), rooms))
    boss = np.asarray((s.en_boss & s.en_alive).any(-1))
    recs = [Recorder() for _ in range(rooms)]
    live = np.ones(rooms, bool)
    end = {"cleared": 0, "dead": 0, "timeout": 0, "hits": 0}
    key = jax.random.PRNGKey(seed + 1)
    while live.any():
        key, k = jax.random.split(key)
        (s, o), (states, out) = chunk(params, s, o, k)
        states, out = jax.device_get((states, out))
        for i in np.flatnonzero(live):
            rec = recs[i]
            for t in range(CHUNK):
                m = to_raw(State(*(x[t, i] for x in states)))
                if boss[i]:
                    m["room"]["type"] = ROOM_BOSS
                rec.obs(m)
                for u in np.flatnonzero(out["hit"][t, i]):
                    cause = CAUSE_ORDER[out["cause"][t, i, u]]
                    rec.hit(cause, sub=int(out["who"][t, i, u]))
                end["hits"] += int(out["hits"][t, i])
                if out["done"][t, i]:
                    how = next(h for h in ("cleared", "dead", "timeout") if out[h][t, i])
                    end[how] += 1
                    rec.close(how)
                    live[i] = False
                    break
    return [f for r in recs for f in r.fights], end


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Measure a policy's fights in the sim")
    ap.add_argument("policy", type=Path, help="run dir or .npz file")
    ap.add_argument("--rooms", type=int, default=768)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--max-steps", type=int, default=1800,
                    help="decisions per room, 15 a second (default 1800, the game's 120 s)")
    ap.add_argument("--set", action="append", default=[], metavar="sim.KEY=VALUE",
                    help="sim.config.SimConfig override (repeatable)")
    ap.add_argument("--json", type=Path, help="also write the measures to this file")
    args = ap.parse_args(argv)
    os.nice(10)

    from train.ppo import DEFAULT_CONFIG, load_config, sim_config
    sc = dataclasses.replace(sim_config(load_config(DEFAULT_CONFIG, args.set)["sim"]),
                             max_steps=args.max_steps)
    p = args.policy / "policy.npz" if args.policy.is_dir() else args.policy
    t0 = time.time()
    fights, end = rollout(p, sc, args.rooms, args.seed)
    print(f"{args.rooms} sim rooms, seed {args.seed}: {end['cleared']} cleared, {end['dead']} "
          f"died, {end['timeout']} ran out of time; {end['hits']} hits, "
          f"{sum(len(f['hits']) for f in fights)} recorded; {time.time() - t0:.0f} s\n")
    got = summary(fights)
    print("\n".join(table({"sim": got})))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(got | {
            "policy": str(args.policy), "rooms": args.rooms, "seed": args.seed,
            "max_steps": args.max_steps, "set": args.set, "ended": end}, indent=1),
            encoding="utf-8")


if __name__ == "__main__":
    main()
