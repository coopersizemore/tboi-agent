"""PPO for the low-level fighter in the JAX sim (SPEC §12.3). JAX: run in WSL2 or on Linux.

    python -m train.ppo --name ppo-first                      # config: train/configs/ppo.toml
    python -m train.ppo --name ppo-small --set ppo.total_steps=5000000 --set sim.n_enemies=[1,2]
    python -m train.ppo --name ppo-bcinit --set ppo.init="runs/m3-first-v7/policy.npz"
    -> runs/<name>/{policy.npz, best.npz, config.json, metrics.jsonl, summary.md}

PureJaxRL-style: `n_envs` sim rooms step in parallel on the GPU (vmap, auto-reset),
a `lax.scan` collects `n_steps` decisions, then GAE and clipped PPO run for `epochs`
passes over `minibatches` minibatches, all inside one jitted update. The network
is `agent.policy_net` (`forward_value`), so the export (`policy.npz`) plays in the
real game with `--policy runs/<name>` like a BC policy.

- Input normalization is fixed before training from a random-play rollout
  (`stats_*`), or taken from the BC policy with `init`.
- Episode ends: room cleared or death (terminal), or the sim's `max_steps`
  (a time limit, not an outcome: GAE bootstraps from the value of the cut-off
  step's own next observation, so stalling until the timer runs out isn't
  scored as a free, penalty-free ending).
- Room sequences (`sim.seq_rooms`, task T2): clearing a room that isn't the last goes on to
  the next with the same health. That is no ending: values flow on, so a heart lost now is
  worth what it costs later. Needs a longer horizon (`gamma`); `value_warmup` updates then
  train the value head alone, because an `init` policy's values assume its own horizon.
- Every `eval_every` updates: a greedy eval on `eval_envs` fixed rooms (first
  episode each): clear rate, hits per room, deaths. `policy.npz` is the latest,
  `best.npz` the best eval (clears, then fewer hits). With sequences it also plays
  `eval_seq_envs` runs of `eval_seq_rooms` rooms from 3 hearts, and `best.npz` is the one
  that gets through most rooms. Sim numbers are a proxy:
  the real-game room suite decides (SPEC §14).

JAX is imported inside functions, so the NumPy parts are importable on Windows.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import time
from pathlib import Path

import numpy as np

from agent import policy_net as net
from bridge import schema as S
from tools.provenance import git_info
from train.config import apply_overrides

DEFAULT_CONFIG = Path(__file__).parent / "configs" / "ppo.toml"


# --------------------------------------------------------------------------- config

def load_config(path: Path | str = DEFAULT_CONFIG, overrides: list[str] | None = None
                ) -> dict:
    """The TOML config, its [sim] table filled with `SimConfig` defaults, then overrides."""
    import tomllib

    from sim.config import SimConfig
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    defaults = {k: list(v) if isinstance(v, tuple) else v
                for k, v in dataclasses.asdict(SimConfig()).items()}
    cfg["sim"] = {**defaults, **cfg.get("sim", {})}
    return apply_overrides(cfg, overrides)


def sim_config(d: dict):
    """A `SimConfig` from the [sim] table (lists -> tuples; unknown keys are errors)."""
    from sim.config import SimConfig
    fields = {f.name for f in dataclasses.fields(SimConfig)}
    unknown = set(d) - fields
    if unknown:
        raise SystemExit(f"unknown [sim] keys: {sorted(unknown)}")
    return SimConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in d.items()})


def n_updates(pc: dict) -> int:
    return max(int(pc["total_steps"]) // (int(pc["n_envs"]) * int(pc["n_steps"])), 1)


# --------------------------------------------------------------------------- pieces (JAX)

def gae(rewards, values, terminated, truncated, boot_values, last_value,
        gamma: float, lam: float):
    """Generalized advantage estimation over (T, N) arrays. Returns (advantages, returns).

    Either way an episode ends with step t, step t+1 is a fresh room (auto-reset),
    so neither its value nor its advantage flows back into step t. Then:
    - `terminated[t]` (cleared, died): nothing comes after, the bootstrap is 0.
    - `truncated[t]` (the sim's time limit): the room would have gone on, so
      bootstrap from `boot_values[t]`, the value of step t's own next
      observation (before the reset). Ignored where `truncated` is false.
    """
    import jax
    import jax.numpy as jnp

    def back(carry, x):
        adv_next, v_next = carry
        r, v, term, trunc, vb = x
        nxt = jnp.where(trunc > 0, vb, v_next)
        delta = r + gamma * nxt * (1.0 - term) - v
        adv = delta + gamma * lam * (1.0 - jnp.maximum(term, trunc)) * adv_next
        return (adv, v), adv

    f32 = jnp.float32
    _, adv = jax.lax.scan(back, (jnp.zeros_like(last_value), last_value),
                          (rewards, values, terminated.astype(f32), truncated.astype(f32),
                           boot_values), reverse=True)
    return adv, adv + values


def log_probs(lm, ls, move, shoot):
    """Joint log-probability of factored actions and the summed entropy."""
    import jax
    import jax.numpy as jnp
    pm, ps = jax.nn.log_softmax(lm), jax.nn.log_softmax(ls)
    lp = (jnp.take_along_axis(pm, move[..., None], -1)[..., 0]
          + jnp.take_along_axis(ps, shoot[..., None], -1)[..., 0])
    ent = -(jnp.exp(pm) * pm).sum(-1) - (jnp.exp(ps) * ps).sum(-1)
    return lp, ent


def ppo_loss(params, stats, arch, batch, clip: float, vf_coef: float, ent_coef: float):
    import jax.numpy as jnp
    lm, ls, v = net.forward_value(params, stats, batch["obs"], arch, jnp)
    lp, ent = log_probs(lm, ls, batch["move"], batch["shoot"])
    ratio = jnp.exp(lp - batch["logp"])
    adv = batch["adv"]
    adv = (adv - adv.mean()) / (adv.std() + 1e-8)
    pg = -jnp.minimum(ratio * adv, jnp.clip(ratio, 1 - clip, 1 + clip) * adv).mean()
    v_clip = batch["value"] + jnp.clip(v - batch["value"], -clip, clip)
    vl = 0.5 * jnp.maximum((v - batch["ret"]) ** 2, (v_clip - batch["ret"]) ** 2).mean()
    e = ent.mean()
    loss = pg + vf_coef * vl - ent_coef * e
    aux = {"pg_loss": pg, "v_loss": vl, "entropy": e,
           "approx_kl": ((ratio - 1) - jnp.log(ratio)).mean(),
           "clip_frac": (jnp.abs(ratio - 1) > clip).mean()}
    return loss, aux


def make_env(sc):
    """(v_reset(keys), v_step(states, actions, keys)) with auto-reset, vmapped.

    v_step returns (state, obs, reward, done, info, final_obs): where the room is over
    (`info["room_done"]`), state and obs are a fresh room's, and `final_obs` is the step's
    own observation before that (needed to bootstrap a time-limit cut-off). `done` is the
    end of the episode: not when a cleared room leads to the next of a sequence.
    """
    import jax
    import jax.numpy as jnp

    from sim.env import reset, step

    def auto_step(state, action, key):
        k1, k2 = jax.random.split(key)
        s, obs, r, d, info = step(state, action, k1, sc)
        on = info["cleared"] & ~info["dead"] & (s.rooms_left > 1)
        rs, robs = reset(k2, sc, s, on)
        s = jax.tree.map(lambda a, b: jnp.where(d, a, b), rs, s)
        next_obs = jax.tree.map(lambda a, b: jnp.where(d, a, b), robs, obs)
        return s, next_obs, r, d & ~on, {**info, "room_done": d}, obs

    return jax.vmap(lambda k: reset(k, sc)), jax.vmap(auto_step)


def make_eval(sc, arch, stats, n_envs: int, seed: int):
    """A jitted greedy eval: the first episode of `n_envs` fixed rooms."""
    import jax
    import jax.numpy as jnp

    from sim.env import reset, step
    keys = jax.random.split(jax.random.PRNGKey(seed), n_envs)
    s0, o0 = jax.vmap(lambda k: reset(k, sc))(keys)
    v_step = jax.vmap(step, in_axes=(0, 0, 0, None))

    @jax.jit
    def evaluate(params):
        def body(c, k):
            s, o, done, hits, cleared, dead, length, blocked, off = c
            lm, ls = net.forward(params, stats, o, arch, jnp)
            a = jnp.stack([lm.argmax(-1), ls.argmax(-1)], -1).astype(jnp.int32)
            s2, o2, _, d, info = v_step(s, a, jax.random.split(k, n_envs), sc)
            live = ~done
            return (s2, o2, done | d, hits + info["hits"] * live,
                    cleared | (info["cleared"] & live), dead | (info["dead"] & live),
                    length + live, blocked + info["blocked"] * live,
                    off + info["standoff"] * live), None

        z = jnp.zeros(n_envs, jnp.int32)
        f = jnp.zeros(n_envs, bool)
        (s, o, done, hits, cleared, dead, length, blocked, off), _ = jax.lax.scan(
            body, (s0, o0, f, z, f, f, z, z.astype(jnp.float32),
                   z.astype(jnp.float32)),
            jax.random.split(jax.random.PRNGKey(seed + 1), sc.max_steps))
        return {"clear_rate": cleared.mean(), "hits_per_room": hits.mean(),
                "death_rate": dead.mean(), "steps_per_room": length.mean(),
                "blocked_per_room": blocked.mean(),
                "standoff_steps_per_room": off.mean()}

    return evaluate


def make_seq_eval(sc, arch, stats, n_envs: int, seed: int, rooms: int, max_steps: int):
    """A jitted greedy eval of whole sequences: `n_envs` fixed runs of `rooms` rooms from 3
    hearts, until death, a room's time limit, the last clear or `max_steps` decisions."""
    import jax
    import jax.numpy as jnp
    sc = dataclasses.replace(sc, seq_rooms=(rooms, rooms), hearts=(6, 6), soul_prob=0.0)
    v_reset, v_step = make_env(sc)
    s0, o0 = v_reset(jax.random.split(jax.random.PRNGKey(seed), n_envs))

    @jax.jit
    def evaluate(params):
        def body(c, k):
            s, o, m = c
            lm, ls = net.forward(params, stats, o, arch, jnp)
            a = jnp.stack([lm.argmax(-1), ls.argmax(-1)], -1).astype(jnp.int32)
            s, o, _, d, info, _ = v_step(s, a, jax.random.split(k, n_envs))
            live = ~m["over"]
            m = {"over": m["over"] | d, "cleared": m["cleared"] + (info["cleared"] & live),
                 "hits": m["hits"] + info["hits"] * live, "dead": m["dead"] | (info["dead"] & live),
                 "steps": m["steps"] + live}
            return (s, o, m), None

        z, f = jnp.zeros(n_envs, jnp.int32), jnp.zeros(n_envs, bool)
        m0 = {"over": f, "cleared": z, "hits": z, "dead": f, "steps": z}
        (_, _, m), _ = jax.lax.scan(body, (s0, o0, m0),
                                    jax.random.split(jax.random.PRNGKey(seed + 1), max_steps))
        done = m["cleared"].sum()
        return {"rooms_cleared": m["cleared"].mean(), "finished": (m["cleared"] >= rooms).mean(),
                "death_rate": m["dead"].mean(), "cut_off": (~m["over"]).mean(),
                "hits_per_room": m["hits"].sum() / jnp.maximum(done + m["dead"].sum(), 1),
                "steps_per_room": m["steps"].sum() / jnp.maximum(done + m["dead"].sum(), 1)}

    return evaluate


def random_stats(sc, arch, n_envs: int, n_steps: int, seed: int) -> dict:
    """Input normalization from a random-play rollout (agent.policy_net.compute_stats)."""
    import jax

    v_reset, v_step = make_env(sc)
    key = jax.random.PRNGKey(seed + 12345)
    s, o = v_reset(jax.random.split(key, n_envs))
    batches = []
    for _ in range(n_steps):
        key, ka, ks, ke = jax.random.split(key, 4)
        a = jax.numpy.stack([jax.random.randint(ka, (n_envs,), 0, S.N_MOVE),
                             jax.random.randint(ks, (n_envs,), 0, S.N_SHOOT)], -1)
        s, o, *_ = v_step(s, a, jax.random.split(ke, n_envs))
        batches.append(jax.tree.map(np.asarray, o))
    obs = {k: np.concatenate([b[k] for b in batches]) for k in batches[0]}
    return net.compute_stats(obs, arch)


# --------------------------------------------------------------------------- training

def train(cfg: dict, name: str) -> Path:
    import jax
    import jax.numpy as jnp
    import optax

    pc = cfg["ppo"]
    sc = sim_config(cfg.get("sim", {}))
    N, T = int(pc["n_envs"]), int(pc["n_steps"])
    E, M = int(pc["epochs"]), int(pc["minibatches"])
    if (N * T) % M:
        raise SystemExit(f"n_envs * n_steps ({N * T}) must divide into {M} minibatches")
    updates = n_updates(pc)
    seed = int(pc["seed"])
    out = Path(cfg["out"]["root"]) / name
    out.mkdir(parents=True, exist_ok=True)
    git = git_info()
    (out / "config.json").write_text(json.dumps({"name": name, "git": git, **cfg}, indent=2),
                                     encoding="utf-8")
    print(f"PPO {name}: {updates} updates of {N} envs x {T} steps; "
          f"jax {jax.__version__} on {jax.devices()}")

    if pc.get("init"):
        params, stats, arch, _ = net.load(pc["init"])
        params = net.add_value_head(params, arch, seed)
        print(f"init from {pc['init']} (its arch and input stats)")
    else:
        arch = net.Arch.from_dict(cfg["model"])
        stats = random_stats(sc, arch, int(pc["stats_envs"]), int(pc["stats_steps"]), seed)
        params = net.init_params(arch, seed, value=True)
    params = jax.tree.map(jnp.asarray, params)
    j_stats = jax.tree.map(jnp.asarray, stats)

    lr = float(pc["lr"])
    sched = (optax.linear_schedule(lr, 0.0, updates * E * M) if pc["anneal_lr"]
             else optax.constant_schedule(lr))
    opt = optax.chain(optax.clip_by_global_norm(float(pc["max_grad_norm"])),
                      optax.adam(sched, eps=1e-5))
    opt_state = opt.init(params)

    v_reset, v_step = make_env(sc)
    key = jax.random.PRNGKey(seed)
    key, kr = jax.random.split(key)
    env_s, env_o = v_reset(jax.random.split(kr, N))
    ep = {"ret": jnp.zeros(N), "len": jnp.zeros(N, jnp.int32), "hits": jnp.zeros(N, jnp.int32)}
    seq = sc.seq_rooms != (1, 1)
    warmup = int(pc.get("value_warmup", 0))
    gamma, lam = float(pc["gamma"]), float(pc["gae_lambda"])
    clip, vf, ent = float(pc["clip"]), float(pc["vf_coef"]), float(pc["ent_coef"])

    def rollout_step(c, _):
        params, s, o, key, ep = c
        key, km, ks, ke = jax.random.split(key, 4)
        lm, ls, v = net.forward_value(params, j_stats, o, arch, jnp)
        move = jax.random.categorical(km, lm).astype(jnp.int32)
        shoot = jax.random.categorical(ks, ls).astype(jnp.int32)
        lp, _ = log_probs(lm, ls, move, shoot)
        s2, o2, r, d, info, o_final = v_step(s, jnp.stack([move, shoot], -1),
                                             jax.random.split(ke, N))
        term = d & (info["cleared"] | info["dead"])
        trunc = d & ~term                                  # the time limit, nothing else
        # The cut-off rooms' value (one more forward pass, only when any timed out).
        boot = jax.lax.cond(
            trunc.any(), lambda: net.forward_value(params, j_stats, o_final, arch, jnp)[2],
            lambda: jnp.zeros_like(v))
        # Episode counters are per room, also in a sequence: comparable between runs.
        rd = info["room_done"]
        ret, ln, hits = ep["ret"] + r, ep["len"] + 1, ep["hits"] + info["hits"]
        tr = {"obs": o, "move": move, "shoot": shoot, "logp": lp, "value": v, "reward": r,
              "done": rd, "seq_done": d, "term": term, "trunc": trunc, "boot": boot,
              "ep_ret": jnp.where(rd, ret, 0.0), "ep_len": jnp.where(rd, ln, 0),
              "ep_hits": jnp.where(rd, hits, 0), "ep_clear": rd & info["cleared"],
              "ep_dead": rd & info["dead"]}
        ep = {"ret": jnp.where(rd, 0.0, ret), "len": jnp.where(rd, 0, ln),
              "hits": jnp.where(rd, 0, hits)}
        return (params, s2, o2, key, ep), tr

    grad_fn = jax.value_and_grad(ppo_loss, has_aux=True)

    @jax.jit
    def update(params, opt_state, s, o, key, ep, train_policy):
        (params, s, o, key, ep), tr = jax.lax.scan(rollout_step, (params, s, o, key, ep),
                                                   None, length=T)
        _, _, last_v = net.forward_value(params, j_stats, o, arch, jnp)
        adv, ret = gae(tr["reward"], tr["value"], tr["term"], tr["trunc"], tr["boot"], last_v,
                       gamma, lam)
        flat = {"obs": jax.tree.map(lambda x: x.reshape(N * T, *x.shape[2:]), tr["obs"]),
                **{k: tr[k].reshape(N * T) for k in ("move", "shoot", "logp", "value")},
                "adv": adv.reshape(N * T), "ret": ret.reshape(N * T)}

        def epoch(c, k):
            params, opt_state = c
            perm = jax.random.permutation(k, N * T).reshape(M, -1)

            def minibatch(c, idx):
                params, opt_state = c
                b = jax.tree.map(lambda x: x[idx], flat)
                (_, aux), g = grad_fn(params, j_stats, arch, b, clip, vf, ent)
                if warmup:                     # until then only the value head learns
                    g = {k: v if k.startswith("head/value") else v * train_policy
                         for k, v in g.items()}
                upd, opt_state = opt.update(g, opt_state, params)
                return (optax.apply_updates(params, upd), opt_state), aux

            return jax.lax.scan(minibatch, (params, opt_state), perm)

        key, ku = jax.random.split(key)
        (params, opt_state), aux = jax.lax.scan(epoch, (params, opt_state),
                                                jax.random.split(ku, E))
        n_done = tr["done"].sum()
        div = jnp.maximum(n_done, 1)
        m = {k: v.mean() for k, v in aux.items()}
        m |= {"episodes": n_done, "ep_return": tr["ep_ret"].sum() / div,
              "ep_len": tr["ep_len"].sum() / div, "hits_per_ep": tr["ep_hits"].sum() / div,
              "clear_rate": tr["ep_clear"].sum() / div, "death_rate": tr["ep_dead"].sum() / div,
              "timeout_rate": tr["trunc"].sum() / div,
              "reward_per_step": tr["reward"].mean(),
              # How much of the returns the value head explains (1 = all).
              "explained_var": 1 - (ret - tr["value"]).var() / jnp.maximum(ret.var(), 1e-8)}
        if seq:
            m["rooms_per_seq"] = n_done / jnp.maximum(tr["seq_done"].sum(), 1)
        return params, opt_state, s, o, key, ep, m

    evaluate = make_eval(sc, arch, j_stats, int(pc["eval_envs"]), seed + 999)
    evaluate_seq = make_seq_eval(
        sc, arch, j_stats, int(pc["eval_seq_envs"]), seed + 1999, int(pc["eval_seq_rooms"]),
        int(pc["eval_seq_steps"])) if seq else None
    best, history = None, []
    metrics_f = open(out / "metrics.jsonl", "w", encoding="utf-8")
    t0 = time.time()
    try:
        for u in range(1, updates + 1):
            params, opt_state, env_s, env_o, key, ep, m = update(
                params, opt_state, env_s, env_o, key, ep, jnp.float32(u > warmup))
            m = {k: float(v) for k, v in m.items()}
            steps = u * N * T
            m |= {"update": u, "steps": steps, "seconds": round(time.time() - t0, 1)}
            if u % int(pc["eval_every"]) == 0 or u == updates:
                ev = {f"eval_{k}": float(v) for k, v in evaluate(params).items()}
                if evaluate_seq is not None:
                    ev |= {f"eval_seq_{k}": float(v) for k, v in evaluate_seq(params).items()}
                m |= ev
                history.append(m)
                meta = {"name": name, "kind": "ppo", "steps": steps, "git": git, **ev}
                np_params = jax.tree.map(np.asarray, params)
                net.save(out / "policy.npz", np_params, stats, arch, meta)
                score = ((ev["eval_seq_rooms_cleared"], -ev["eval_seq_hits_per_room"]) if seq
                         else (ev["eval_clear_rate"], -ev["eval_hits_per_room"]))
                if best is None or score > best[0]:
                    best = (score, m)
                    net.save(out / "best.npz", np_params, stats, arch, meta)
                print(f"update {u}/{updates}  steps {steps:,}  {steps / m['seconds']:,.0f}/s  "
                      f"return {m['ep_return']:.2f}  clear {m['clear_rate']:.2f}  "
                      f"timeout {m['timeout_rate']:.2f}  "
                      f"| eval clear {ev['eval_clear_rate']:.2f}  "
                      f"hits/room {ev['eval_hits_per_room']:.2f}  "
                      f"deaths {ev['eval_death_rate']:.2f}"
                      + (f"  | sequence: {ev['eval_seq_rooms_cleared']:.2f} rooms, "
                         f"{ev['eval_seq_hits_per_room']:.2f} hits/room" if seq else ""),
                      flush=True)
            metrics_f.write(json.dumps(m) + "\n")
            metrics_f.flush()
    finally:
        metrics_f.close()
    (out / "summary.md").write_text(summary_markdown(name, cfg, sc, history, best, git),
                                    encoding="utf-8")
    print(f"wrote {out}")
    return out


def summary_markdown(name: str, cfg: dict, sc, history: list[dict], best,
                     git: dict | None = None) -> str:
    lines = [f"# PPO run {name}", ""]
    if git:
        lines.append(f"- commit `{git['commit']}`"
                     + (" (with uncommitted edits)" if git["dirty"] else ""))
    lines += [f"- init: `{cfg['ppo'].get('init') or 'scratch'}`",
              f"- ppo: `{json.dumps(cfg['ppo'])}`",
              f"- model: `{json.dumps(cfg.get('model', {}))}`",
              f"- sim: `{json.dumps(dataclasses.asdict(sc))}`", ""]
    if best:
        b = best[1]
        lines += [f"Best sim eval (`best.npz`): update {b['update']} ({b['steps']:,} steps), "
                  f"clear {b['eval_clear_rate']:.1%}, {b['eval_hits_per_room']:.2f} hits per room, "
                  f"deaths {b['eval_death_rate']:.1%}. Greedy, first episode of "
                  f"{cfg['ppo']['eval_envs']} fixed sim rooms. A proxy: the real-game room "
                  "suite decides.", ""]
        if "eval_seq_rooms_cleared" in b:
            lines += [f"Sequences of {cfg['ppo']['eval_seq_rooms']} rooms from 3 hearts "
                      f"(what `best.npz` is chosen by): {b['eval_seq_rooms_cleared']:.2f} rooms "
                      f"cleared, {b['eval_seq_finished']:.1%} finished, "
                      f"{b['eval_seq_hits_per_room']:.2f} hits per room.", ""]
    lines += ["| update | steps | train return | train clear | eval clear | eval hits/room "
              "| eval deaths | entropy | approx KL |",
              "|---|---|---|---|---|---|---|---|---|"]
    for m in history:
        lines.append(f"| {m['update']} | {m['steps']:,} | {m['ep_return']:.2f} | "
                     f"{m['clear_rate']:.1%} | {m['eval_clear_rate']:.1%} | "
                     f"{m['eval_hits_per_room']:.2f} | {m['eval_death_rate']:.1%} | "
                     f"{m['entropy']:.2f} | {m['approx_kl']:.4f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="PPO in the JAX sim (WSL2/Linux)")
    ap.add_argument("--name", required=True, help="run name: output under runs/<name>")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="override a config value (repeatable)")
    args = ap.parse_args(argv)
    train(load_config(args.config, args.set), args.name)


if __name__ == "__main__":
    main()
