"""Behavior cloning for the low-level policy (SPEC §12.2). JAX: run in WSL2 or on Linux.

    python -m train.bc --data data/bc/first                     # config: train/configs/bc.toml
    python -m train.bc --data data/bc/first --name bc-lr3e4 --set train.lr=3e-4
    -> runs/<name>/{policy.npz, config.json, metrics.jsonl, summary.md}

`policy.npz` is the export: weights, input stats and an architecture
descriptor that `agent/policy_numpy.py` loads on the Windows side (the forward
pass is the shared `agent.policy_net.forward`).

Training:
- loss: per-head cross-entropy with label smoothing and class weights
  ((frequency)^-power); the shoot head is masked on WAIT steps, where the live
  agent ignores the policy's shoot (train/dataset.py).
- augmentation: random left/right and up/down mirroring of each sample.
- the checkpoint kept is the one with the lowest val loss (weighted, unsmoothed);
  training stops after `patience` epochs without improvement.
- fine-tuning (M5): `train.init` starts from an existing policy.npz (its arch and
  input stats; [model] is ignored), e.g. a PPO policy fine-tuned on takeover
  corrections. Its value head is carried through untouched, so the result can go
  back into PPO. `train.anchor_kl` adds KL(start policy || new policy) per head, to
  keep a small corrections set from undoing what the start policy knew.
  `train.correction_weight` weights takeover corrections (dataset `source` 1).
- metrics per head on val: accuracy, balanced accuracy (mean per-class recall),
  per-class recall and the confusion matrix, against the majority-class
  baseline. These are a proxy: the room and floor suites decide (SPEC §14).

JAX is imported inside `train()` only, so the NumPy helpers here are tested on
Windows without it.
"""

from __future__ import annotations

import argparse
import copy
import json
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from agent import policy_net as net
from bridge import schema as S
from tools.provenance import git_info
from train import augment
from train.config import load_toml
from train.dataset import MODES, load_split

DEFAULT_CONFIG = Path(__file__).parent / "configs" / "bc.toml"
HEADS = (("move", S.MOVE), ("shoot", S.SHOOT))
WAIT = MODES.index("wait")


# --------------------------------------------------------------------------- config

def load_config(path: Path | str = DEFAULT_CONFIG, overrides: list[str] | None = None
                ) -> dict:
    """TOML config plus `section.key=value` overrides (values parsed as TOML)."""
    return load_toml(path, overrides)


def mirror_axes(cfg: dict) -> tuple[int, ...]:
    names = cfg["train"].get("mirror", [])
    bad = set(names) - {"x", "y"}
    if bad:
        raise SystemExit(f"train.mirror: unknown axes {sorted(bad)}")
    return tuple(ax for ax, n in enumerate(("x", "y")) if n in names)


# --------------------------------------------------------------------------- numpy helpers

def class_weights(labels: np.ndarray, n: int, power: float) -> np.ndarray:
    """(freq)^-power per class, normalized so the mean weight over samples is 1.

    Classes never seen get the largest seen weight (they can't affect the loss
    anyway, but a finite value keeps the table printable).
    """
    counts = np.bincount(labels.astype(np.int64), minlength=n).astype(np.float64)
    if counts.sum() == 0:
        return np.ones(n, np.float32)
    freq = counts / counts.sum()
    w = np.zeros(n)
    seen = counts > 0
    w[seen] = freq[seen] ** -power
    w /= (freq * w).sum()
    w[~seen] = w[seen].max()
    return w.astype(np.float32)


def head_metrics(logits: np.ndarray, labels: np.ndarray, names: tuple[str, ...],
                 train_labels: np.ndarray | None = None, prev: np.ndarray | None = None
                 ) -> dict:
    """Accuracy, balanced accuracy, per-class recall, confusion (rows = label).

    With `prev` (the previous step's action): `change_rate`, the share of steps
    where the human's action differs from the previous one, `accuracy_on_change`
    on those steps, and `repeat_accuracy`, what always repeating would score.
    """
    n = len(names)
    pred = logits.argmax(-1)
    conf = np.zeros((n, n), np.int64)
    np.add.at(conf, (labels.astype(np.int64), pred), 1)
    support = conf.sum(1)
    recall = np.where(support > 0, np.diag(conf) / np.maximum(support, 1), np.nan)
    out = {
        "samples": int(len(labels)),
        "accuracy": float((pred == labels).mean()) if len(labels) else float("nan"),
        "balanced_accuracy": float(np.nanmean(recall)) if support.any() else float("nan"),
        "recall": {names[i]: (None if np.isnan(r) else round(float(r), 4))
                   for i, r in enumerate(recall)},
        "confusion": conf.tolist(),
    }
    if prev is not None and len(labels):
        changed = labels != prev
        out["change_rate"] = float(changed.mean())
        out["accuracy_on_change"] = (float((pred[changed] == labels[changed]).mean())
                                     if changed.any() else float("nan"))
        out["repeat_accuracy"] = float((~changed).mean())
    if train_labels is not None and len(labels):
        majority = int(np.bincount(train_labels.astype(np.int64), minlength=n).argmax())
        out["majority_class"] = names[majority]
        out["majority_accuracy"] = float((labels == majority).mean())
    return out


def sample_weights(d: dict[str, np.ndarray], change_weight: float = 1.0,
                   correction_weight: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Per-sample loss weights (move, shoot).

    Steps where the human changed action count `change_weight` times (the rare
    decisions copying can't explain); takeover corrections (`source` 1) count
    `correction_weight` times; WAIT steps don't train shoot (weight 0).
    """
    prev_move, prev_shoot = prev_actions(d)
    src = d.get("source")
    corr = (np.where(src == 1, correction_weight, 1.0) if src is not None
            else np.ones(len(d["act/move"])))
    move_w = np.where(d["act/move"] != prev_move, change_weight, 1.0) * corr
    shoot_w = (np.where(d["act/shoot"] != prev_shoot, change_weight, 1.0) * corr
               * (d["mode"] != WAIT))
    return move_w.astype(np.float32), shoot_w.astype(np.float32)


def split_value_head(params: dict) -> tuple[dict, dict]:
    """(policy params, value-head params). BC never trains the value head: it is set
    aside (weight decay would shrink it otherwise) and put back at export."""
    value = {k: v for k, v in params.items() if k.startswith("head/value/")}
    return {k: v for k, v in params.items() if k not in value}, value


def resolve_init(cfg: dict) -> tuple[dict | None, dict | None, net.Arch, dict, str]:
    """(params, stats, arch, value-head params, init path) for a run.

    From scratch: (None, None, arch from [model], {}, ""). With `train.init`: the
    policy's weights, input stats and arch; its arch replaces cfg["model"] so the
    run's config.json and summary show what was actually trained.
    """
    init = str(cfg["train"].get("init") or "")
    if not init:
        if float(cfg["train"].get("anchor_kl", 0.0)):
            raise SystemExit("train.anchor_kl needs train.init (a policy to stay near)")
        return None, None, net.Arch.from_dict(cfg["model"]), {}, ""
    path = Path(init)
    if path.is_dir():
        path = path / "policy.npz"
    params, stats, arch, _ = net.load(path)
    params, value = split_value_head(params)
    cfg["model"] = asdict(arch)
    return params, stats, arch, value, str(path)


def batch_indices(n: int, batch: int, rng: np.random.Generator):
    """Shuffled minibatches; the last partial one is dropped (fixed shapes for jit)."""
    order = rng.permutation(n)
    for i in range(0, n - batch + 1, batch):
        yield order[i:i + batch]


def obs_of(d: dict[str, np.ndarray], idx=slice(None)) -> dict[str, np.ndarray]:
    return {k: d[f"obs/{k}"][idx] for k in S.OBS_SPEC}


_PF = S.PLAYER_FEATURES
_PREV_MOVE = slice(_PF.index("prev_move_none"), _PF.index("prev_move_none") + S.N_MOVE)
_PREV_SHOOT = slice(_PF.index("prev_shoot_none"), _PF.index("prev_shoot_none") + S.N_SHOOT)


STILL_SPEED = 0.02          # tiles per update: below this the player counts as standing


def start_metrics(pred_move: np.ndarray, d: dict[str, np.ndarray]) -> dict:
    """Standing still: how often the human moves off (`start_rate`), how often the policy
    moves when the human did (`start_recall`), and how often it moves when the human
    stayed (`false_start`). A policy that freezes in the game has start_recall ~ 0."""
    p = d["obs/player"]
    speed = np.hypot(p[:, _PF.index("vx")], p[:, _PF.index("vy")])
    still = speed < STILL_SPEED
    human_go = d["act/move"] != 0
    pol_go = pred_move != 0
    def rate(mask, x):
        return float(x[mask].mean()) if mask.any() else float("nan")
    return {"still_share": float(still.mean()),
            "start_rate": rate(still, human_go),
            "start_recall": rate(still & human_go, pol_go),
            "false_start": rate(still & ~human_go, pol_go)}


def prev_actions(d: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """The previous step's (move, shoot), read back from the one-hots in `player`."""
    p = d["obs/player"]
    return p[:, _PREV_MOVE].argmax(-1), p[:, _PREV_SHOOT].argmax(-1)


# --------------------------------------------------------------------------- training

def train(cfg: dict, name: str, data_dir: Path) -> Path:
    import jax
    import jax.numpy as jnp
    import optax

    tc = cfg["train"]
    init_params, init_stats, arch, value_head, init_path = resolve_init(cfg)
    tr = load_split(data_dir / "train.npz")
    va = load_split(data_dir / "val.npz")
    n_tr, n_va = len(tr["act/move"]), len(va["act/move"])
    batch = min(int(tc["batch"]), n_tr)
    if n_tr == 0:
        raise SystemExit(f"{data_dir}: empty training split")
    out = Path(cfg["out"]["root"]) / name
    out.mkdir(parents=True, exist_ok=True)
    git = git_info()
    (out / "config.json").write_text(json.dumps({"name": name, "data": str(data_dir),
                                                 "git": git, **cfg}, indent=2),
                                     encoding="utf-8")
    print(f"train {n_tr} samples, val {n_va}; jax {jax.__version__} on {jax.devices()}")
    n_corr = int((tr["source"] == 1).sum())
    if n_corr:
        print(f"takeover corrections: {n_corr} train samples "
              f"(weight {tc.get('correction_weight', 1.0)})")

    if init_path:
        stats = init_stats     # the weights were trained against these: keep them
        print(f"init from {init_path} (its arch and input stats"
              f"{', value head kept aside' if value_head else ''})")
    else:
        stats = net.compute_stats(obs_of(tr), arch)
    tr_shoot_mask = tr["mode"] != WAIT
    axes = mirror_axes(cfg)
    # Weights follow the class mix training sees: mirroring moves E<->W and N<->S.
    weights = {
        "move": class_weights(_mirrored_labels(tr["act/move"], "move", axes),
                              S.N_MOVE, tc["class_weight_power"]),
        "shoot": class_weights(_mirrored_labels(tr["act/shoot"][tr_shoot_mask], "shoot", axes),
                               S.N_SHOOT, tc["class_weight_power"]),
    }
    print("class weights:", {h: dict(zip(n, np.round(weights[h], 2).tolist(), strict=True))
                             for h, n in HEADS})

    steps_per_epoch = max(n_tr // batch, 1)
    total = steps_per_epoch * int(tc["epochs"])
    lr = float(tc["lr"])
    sched = optax.warmup_cosine_decay_schedule(
        0.0, lr, min(int(tc["warmup_steps"]), total // 2), total, lr * 0.05)
    opt = optax.chain(optax.clip_by_global_norm(float(tc["grad_clip"])),
                      optax.adamw(sched, weight_decay=float(tc["weight_decay"])))
    start = init_params if init_path else net.init_params(arch, int(tc["seed"]))
    params = jax.tree_util.tree_map(jnp.asarray, start)
    anchor_params = params                 # frozen copy of the start (KL anchor)
    anchor = float(tc.get("anchor_kl", 0.0))
    opt_state = opt.init(params)
    j_stats = jax.tree_util.tree_map(jnp.asarray, stats)
    j_w = {h: jnp.asarray(w) for h, w in weights.items()}
    eps = float(tc["label_smoothing"])

    def head_loss(logits, labels, w, mask, smoothing):
        n = logits.shape[-1]
        logp = jax.nn.log_softmax(logits)
        target = jax.nn.one_hot(labels, n) * (1 - smoothing) + smoothing / n
        ce = -(target * logp).sum(-1)
        sw = w[labels] * mask
        return (ce * sw).sum() / jnp.maximum(sw.sum(), 1e-6)

    # The whole training split lives on the GPU (~350 MB, tiles as float16): each step
    # sends only batch indices. Copying every batch from host memory was ~10x slower
    # under WSL2.
    dev = {k: jnp.asarray(v.astype(np.float16) if k == "tiles" else v)
           for k, v in obs_of(tr).items()}
    dev_move = jnp.asarray(tr["act/move"].astype(np.int32))
    dev_shoot = jnp.asarray(tr["act/shoot"].astype(np.int32))
    # Per-sample weights (sample_weights): change steps, corrections, WAIT masks shoot.
    mw, sw = sample_weights(tr, float(tc.get("change_weight", 1.0)),
                            float(tc.get("correction_weight", 1.0)))
    dev_move_w, dev_shoot_w = jnp.asarray(mw), jnp.asarray(sw)

    def kl(logits0, logits, mask):
        p0 = jax.nn.softmax(logits0)
        k = (p0 * (jax.nn.log_softmax(logits0) - jax.nn.log_softmax(logits))).sum(-1)
        return (k * mask).sum() / jnp.maximum(mask.sum(), 1e-6)

    def loss_fn(params, obs, move, shoot, move_w, shoot_w, smoothing):
        lm, ls = net.forward(params, j_stats, obs, arch, jnp)
        l_move = head_loss(lm, move, j_w["move"], move_w, smoothing)
        l_shoot = head_loss(ls, shoot, j_w["shoot"], shoot_w, smoothing)
        total = l_move + l_shoot
        if anchor:
            am, as_ = net.forward(anchor_params, j_stats, obs, arch, jnp)
            am, as_ = jax.lax.stop_gradient(am), jax.lax.stop_gradient(as_)
            total = total + anchor * (kl(am, lm, jnp.ones_like(move_w))
                                      + kl(as_, ls, (shoot_w > 0).astype(jnp.float32)))
        return total, (l_move, l_shoot)

    @jax.jit
    def train_step(params, opt_state, idx, key):
        obs = {k: v[idx] for k, v in dev.items()}
        move, shoot = dev_move[idx], dev_shoot[idx]
        if axes:
            flips = jax.random.bernoulli(key, 0.5, (idx.shape[0], len(axes)))
            obs, move, shoot = augment.apply_mirrors(obs, move, shoot, flips, axes, jnp)
        (loss, parts), grads = jax.value_and_grad(loss_fn, has_aux=True)(
            params, obs, move, shoot, dev_move_w[idx], dev_shoot_w[idx], eps)
        updates, opt_state = opt.update(grads, opt_state, params)
        return optax.apply_updates(params, updates), opt_state, loss, parts

    @jax.jit
    def logits_fn(params, obs):
        return net.forward(params, j_stats, obs, arch, jnp)

    def evaluate(params, d):
        n = len(d["act/move"])
        lm, ls = [], []
        for i in range(0, n, 4096):
            obs = {k: jnp.asarray(v) for k, v in obs_of(d, slice(i, i + 4096)).items()}
            a, b = logits_fn(params, obs)
            lm.append(np.asarray(a))
            ls.append(np.asarray(b))
        lm, ls = np.concatenate(lm), np.concatenate(ls)
        mask = (d["mode"] != WAIT).astype(np.float32)
        l_move = float(head_loss(jnp.asarray(lm), jnp.asarray(d["act/move"].astype(np.int32)),
                                 j_w["move"], jnp.ones(n), 0.0))
        l_shoot = float(head_loss(jnp.asarray(ls), jnp.asarray(d["act/shoot"].astype(np.int32)),
                                  j_w["shoot"], jnp.asarray(mask), 0.0))
        sm = mask > 0
        prev_move, prev_shoot = prev_actions(d)
        starts = start_metrics(lm.argmax(-1), d)
        return {
            "starts": starts,
            "loss": l_move + l_shoot, "loss_move": l_move, "loss_shoot": l_shoot,
            "move": head_metrics(lm, d["act/move"], S.MOVE, tr["act/move"], prev_move),
            "shoot": head_metrics(ls[sm], d["act/shoot"][sm], S.SHOOT,
                                  tr["act/shoot"][tr_shoot_mask], prev_shoot[sm]),
        }

    rng = np.random.default_rng(int(tc["seed"]))
    key = jax.random.PRNGKey(int(tc["seed"]))
    best, best_epoch, best_params = float("inf"), -1, params
    metrics_f = open(out / "metrics.jsonl", "w", encoding="utf-8")
    t0 = time.time()
    try:
        for epoch in range(1, int(tc["epochs"]) + 1):
            losses = []
            for idx in batch_indices(n_tr, batch, rng):
                key, sub = jax.random.split(key)
                params, opt_state, loss, _ = train_step(params, opt_state,
                                                        jnp.asarray(idx, jnp.int32), sub)
                losses.append(loss)
            row = {"epoch": epoch, "train_loss": float(np.mean(jax.device_get(losses))),
                   "seconds": round(time.time() - t0, 1)}
            if n_va:
                ev = evaluate(params, va)
                row |= {"val_loss": ev["loss"], "val_loss_move": ev["loss_move"],
                        "val_loss_shoot": ev["loss_shoot"],
                        "val_move_acc": ev["move"]["accuracy"],
                        "val_move_bal": ev["move"]["balanced_accuracy"],
                        "val_shoot_acc": ev["shoot"]["accuracy"],
                        "val_shoot_bal": ev["shoot"]["balanced_accuracy"],
                        "val_move_acc_change": ev["move"]["accuracy_on_change"],
                        "val_start_recall": ev["starts"]["start_recall"],
                        "val_shoot_acc_change": ev["shoot"]["accuracy_on_change"]}
                if ev["loss"] < best:
                    best, best_epoch, best_params = ev["loss"], epoch, params
            else:
                best_epoch, best_params = epoch, params
            metrics_f.write(json.dumps(row) + "\n")
            metrics_f.flush()
            print("  ".join(f"{k} {v:.4f}" if isinstance(v, float) else f"{k} {v}"
                            for k, v in row.items()))
            if n_va and epoch - best_epoch >= int(tc["patience"]):
                print(f"no val improvement for {tc['patience']} epochs: stopping")
                break
    finally:
        metrics_f.close()

    final = jax.tree_util.tree_map(np.asarray, best_params) | value_head
    result = {"best_epoch": best_epoch,
              "val": evaluate(best_params, va) if n_va else None,
              "train": evaluate(best_params, tr)}
    net.save(out / "policy.npz", final, stats, arch, meta={
        "name": name, "data": str(data_dir), "best_epoch": best_epoch,
        "init": init_path or None,
        "val_loss": best if n_va else None, "trained": time.strftime("%Y-%m-%d %H:%M:%S"),
        "git": git})
    (out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(summary_markdown(name, data_dir, cfg, weights, result, git),
                                    encoding="utf-8")
    print(f"best epoch {best_epoch}; wrote {out}")
    return out


def _mirrored_labels(labels: np.ndarray, head: str, axes: tuple[int, ...]) -> np.ndarray:
    """All 2^len(axes) mirrored copies of `labels` (the class mix training sees)."""
    perms = augment.MOVE_PERM if head == "move" else augment.SHOOT_PERM
    out = [labels.astype(np.int64)]
    for ax in axes:
        out += [perms[ax][x] for x in out]
    return np.concatenate(out)


# --------------------------------------------------------------------------- report

def summary_markdown(name: str, data_dir: Path, cfg: dict, weights: dict, result: dict,
                     git: dict | None = None) -> str:
    lines = [f"# BC run {name}", "", *_commit_line(git),
             f"- data: `{data_dir}`", f"- best epoch: {result['best_epoch']}",
             f"- init: `{cfg['train'].get('init') or 'scratch'}`",
             f"- model: `{json.dumps(cfg['model'])}`",
             f"- train: `{json.dumps(cfg['train'])}`", ""]
    lines += ["Accuracy on change: on the steps where the human's action differs from "
              "the previous step's. Always repeating the previous action would score "
              "the repeat accuracy overall and 0 on change.", "",
              "| split | head | accuracy | balanced acc. | acc. on change (change rate) | "
              "repeat acc. | majority-class acc. |",
              "|---|---|---|---|---|---|---|"]
    for split in ("train", "val"):
        ev = result.get(split)
        if not ev:
            continue
        for head, _ in HEADS:
            m = ev[head]
            maj = m.get("majority_accuracy")
            maj_s = "" if maj is None else f"{maj:.3f} ({m['majority_class']})"
            lines.append(f"| {split} | {head} | {m['accuracy']:.3f} | "
                         f"{m['balanced_accuracy']:.3f} | {m['accuracy_on_change']:.3f} "
                         f"({m['change_rate']:.3f}) | {m['repeat_accuracy']:.3f} | {maj_s} |")
    ev = result.get("val")
    if ev:
        st = ev["starts"]
        lines += ["", f"Standing still ({st['still_share']:.0%} of val steps): the human moves "
                      f"off on {st['start_rate']:.0%} of them. The policy moves on "
                      f"**{st['start_recall']:.0%}** of those (start recall), and on "
                      f"{st['false_start']:.0%} of the ones where the human stayed. A policy "
                      "with start recall near 0 freezes in the game."]
        for head, names in HEADS:
            m = ev[head]
            lines += ["", f"**val {head}** (rows: human, columns: policy; "
                          f"class weight in brackets)", ""]
            lines.append("| | " + " | ".join(names) + " | recall |")
            lines.append("|" + "---|" * (len(names) + 2))
            for i, row in enumerate(m["confusion"]):
                r = m["recall"][names[i]]
                r_s = "" if r is None else f"{r:.2f}"
                lines.append(f"| {names[i]} [{weights[head][i]:.2f}] | "
                             + " | ".join(str(x) for x in row) + f" | {r_s} |")
    lines += ["", "Val metrics are a proxy; the room and floor suites decide (SPEC §14).", ""]
    return "\n".join(lines)


def _commit_line(git: dict | None) -> list[str]:
    if not git:
        return []
    return [f"- commit `{git['commit']}`" + (" (with uncommitted edits)" if git["dirty"] else "")]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Behavior cloning (JAX; run in WSL2/Linux)")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--data", type=Path, default=None, help="dataset dir (overrides data.path)")
    ap.add_argument("--name", default=None, help="run name under runs/ (default: bc-<timestamp>)")
    ap.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="override a config value (repeatable)")
    args = ap.parse_args(argv)
    cfg = load_config(args.config, args.set)
    if args.data is not None:
        cfg = copy.deepcopy(cfg)
        cfg["data"]["path"] = str(args.data)
    data_dir = Path(cfg["data"]["path"])
    if not (data_dir / "train.npz").exists():
        raise SystemExit(f"no train.npz in {data_dir}: build it with `python -m train.dataset`")
    train(cfg, args.name or time.strftime("bc-%Y%m%d-%H%M%S"), data_dir)


if __name__ == "__main__":
    main()
