"""Behavior-cloning dataset: human demo sessions -> (observation, action) arrays (SPEC §12.2).

    python -m train.dataset data/demos                       # every session under data/demos
    python -m train.dataset data/demos/20261216-234922 ... --name first
    -> data/bc/<name>/{train,val}.npz, summary.json, summary.md

NumPy only (no JAX), so it runs on Windows and in WSL.

What's kept (M3 decisions, SPEC §16):
- Only steps the **low level** would own: the room controller's COMBAT and WAIT
  modes, computed offline with the same `World` and `fight_mode` the live agent
  uses. `mode` says which (WAIT steps' shoot label is the human's, but the live
  agent ignores the policy's shoot there; training can mask it).
- Only **human** steps (record mode), no timeouts, and only once the room grid
  is known.
- Sessions recorded with mod 0.2 or newer (older ones lack the raw fields the
  v5 encoder reads), unless `--allow-old`.

Observations are encoded from each session's raw log with the current encoder,
so the dataset always matches the current schema and re-encoding first is never
needed. Re-encoded copies (`<ts>-v5`) hold the same raw log and are skipped as
duplicates.

Splits are by **run** (session + episode), never by frame: a run goes to val
when a hash of its id falls under `--val-pct`, so adding sessions never moves
an existing run between splits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from agent.room_controller import LOW_LEVEL_MODES, fight_mode, new_room_state
from agent.world import World
from bridge import schema as S
from bridge.encode import Encoder
from bridge.logger import read_raw
from bridge.server import event_effects

MIN_MOD_VERSION = (0, 2, 0)
MODES = LOW_LEVEL_MODES                     # index stored in `mode`: 0 combat, 1 wait
UINT8_KEYS = ("tiles",)                     # one-hot channels: stored as uint8, 8x smaller
OUT_ROOT = Path("data/bc")


# --------------------------------------------------------------------------- sessions

def find_sessions(paths: list[Path]) -> list[Path]:
    """Session dirs (holding raw.jsonl.gz) among `paths` and their direct children."""
    out = []
    for p in paths:
        if (p / "raw.jsonl.gz").exists():
            out.append(p)
        elif p.is_dir():
            out.extend(sorted(c for c in p.iterdir() if (c / "raw.jsonl.gz").exists()))
        else:
            raise SystemExit(f"not a session or a folder of sessions: {p}")
    return out


def _raw_identity(session: Path) -> str:
    """Same raw log -> same id (re-encoded copies keep the original raw log)."""
    raw = session / "raw.jsonl.gz"
    h = hashlib.sha1(str(raw.stat().st_size).encode())
    with open(raw, "rb") as f:
        h.update(f.read(1 << 16))
    return h.hexdigest()


def _version(s: str | None) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in str(s).split("."))
    except ValueError:
        return (0,)


def is_val_run(run_id: str, val_pct: float) -> bool:
    h = int(hashlib.sha1(run_id.encode()).hexdigest()[:8], 16)
    return (h % 10000) < val_pct * 100


# --------------------------------------------------------------------------- extraction

@dataclass
class SessionSamples:
    name: str
    mod_version: str | None
    obs: dict[str, list] = field(default_factory=lambda: {k: [] for k in S.OBS_SPEC})
    move: list[int] = field(default_factory=list)
    shoot: list[int] = field(default_factory=list)
    mode: list[int] = field(default_factory=list)
    episode: list[int] = field(default_factory=list)
    frame: list[int] = field(default_factory=list)
    dropped: Counter = field(default_factory=Counter)   # why steps were not kept
    steps: int = 0


def extract_session(session: Path) -> SessionSamples:
    """Walk one session's raw log: encode every obs, label it, keep low-level human steps."""
    out = SessionSamples(session.name, None)
    encoder, world = Encoder(), World()
    room_state = new_room_state(-1, 0)
    episode, prev = 0, (0, 0)
    for rec in read_raw(session):
        m = rec["msg"]
        t = m.get("t")
        if rec["dir"] != "in":
            if t == "act":        # the agent's reply to a control step: the next step's prev
                prev = (int(m.get("move", 0)), int(m.get("shoot", 0)))
            continue
        if t == "hello":
            out.mod_version = m.get("mod_version")
            encoder.reset()
        elif t == "event":
            new_episode, reset_encoder = event_effects(m)
            if new_episode:
                episode += 1
                prev = (0, 0)
                world.reset()
                room_state = new_room_state(-1, 0)
            if reset_encoder:
                encoder.reset()
        elif t == "obs" and "player" in m:
            out.steps += 1
            obs, info = encoder.encode(m, prev)
            control = m.get("mode") == "control"
            if control:               # the agent acted: not a label (human demos only)
                prev = (0, 0)         # replaced by the outgoing act; stays a no-op on a timeout
                out.dropped["agent_control"] += 1
                world.update(m)
                continue
            move, shoot = S.input_bits_to_action(int(m.get("human", 0)))
            step = int(m.get("step", out.steps))
            world.update(m)
            mode = None
            if world.grid_ok:
                if world.room_id != room_state.room_id:
                    room_state = new_room_state(world.room_id, step)
                mode = fight_mode(world, room_state, step)
            if m.get("timeout"):
                out.dropped["timeout"] += 1
            elif not world.grid_ok or info.grid_missing:
                out.dropped["no_grid"] += 1
            elif mode not in MODES:
                out.dropped[f"mode_{mode or 'mid'}"] += 1
            else:
                for k in S.OBS_SPEC:
                    out.obs[k].append(obs[k])
                out.move.append(move)
                out.shoot.append(shoot)
                out.mode.append(MODES.index(mode))
                out.episode.append(episode)
                out.frame.append(int(m.get("frame", 0)))
            prev = (move, shoot)
    return out


# --------------------------------------------------------------------------- assembly

def _stack(parts: list[SessionSamples], runs: list[str], run_of: list[list[int]]
           ) -> dict[str, np.ndarray]:
    arrays: dict[str, np.ndarray] = {}
    for k, (shape, dtype) in S.OBS_SPEC.items():
        rows = [np.asarray(x) for p in parts for x in p.obs[k]]
        dt = np.uint8 if k in UINT8_KEYS else dtype
        arrays[f"obs/{k}"] = (np.stack(rows).astype(dt) if rows
                              else np.zeros((0, *shape), dt))
    arrays["act/move"] = np.array([x for p in parts for x in p.move], np.int8)
    arrays["act/shoot"] = np.array([x for p in parts for x in p.shoot], np.int8)
    arrays["mode"] = np.array([x for p in parts for x in p.mode], np.int8)
    arrays["frame"] = np.array([x for p in parts for x in p.frame], np.int32)
    arrays["run"] = np.array([x for r in run_of for x in r], np.int32)
    arrays["schema_version"] = np.array(S.SCHEMA_VERSION, np.int32)
    arrays["runs"] = np.array(runs)
    return arrays


def build(sessions: list[Path], val_pct: float = 15.0, allow_old: bool = False
          ) -> tuple[dict[str, dict[str, np.ndarray]], dict]:
    """Returns ({"train": arrays, "val": arrays}, summary)."""
    seen: dict[str, str] = {}
    skipped: dict[str, str] = {}
    extracted: list[SessionSamples] = []
    for s in sessions:
        ident = _raw_identity(s)
        if ident in seen:
            skipped[s.name] = f"same raw log as {seen[ident]}"
            continue
        seen[ident] = s.name
        ss = extract_session(s)
        if not allow_old and _version(ss.mod_version) < MIN_MOD_VERSION:
            skipped[s.name] = f"mod {ss.mod_version} < 0.2 (lacks v5 raw fields; --allow-old)"
            continue
        extracted.append(ss)

    # Per split: which samples of which session, and their run index in that split.
    split_parts: dict[str, list[SessionSamples]] = {"train": [], "val": []}
    split_runs: dict[str, list[str]] = {"train": [], "val": []}
    split_run_of: dict[str, list[list[int]]] = {"train": [], "val": []}
    all_runs = sorted({f"{ss.name}/{e}" for ss in extracted for e in ss.episode})
    val_runs = {r for r in all_runs if is_val_run(r, val_pct)}
    if not val_runs and len(all_runs) >= 2 and val_pct > 0:
        # Too few runs for the hash to pick one: take the run with the lowest hash.
        val_runs = {min(all_runs, key=lambda r: hashlib.sha1(r.encode()).hexdigest())}
    for ss in extracted:
        for split in ("train", "val"):
            keep = [i for i, e in enumerate(ss.episode)
                    if (f"{ss.name}/{e}" in val_runs) == (split == "val")]
            if not keep:
                continue
            sub = SessionSamples(ss.name, ss.mod_version,
                                 obs={k: [v[i] for i in keep] for k, v in ss.obs.items()},
                                 move=[ss.move[i] for i in keep],
                                 shoot=[ss.shoot[i] for i in keep],
                                 mode=[ss.mode[i] for i in keep],
                                 episode=[ss.episode[i] for i in keep],
                                 frame=[ss.frame[i] for i in keep])
            runs = split_runs[split]
            idx = []
            for e in sub.episode:
                rid = f"{ss.name}/{e}"
                if rid not in runs:
                    runs.append(rid)
                idx.append(runs.index(rid))
            split_parts[split].append(sub)
            split_run_of[split].append(idx)

    data = {sp: _stack(split_parts[sp], split_runs[sp], split_run_of[sp])
            for sp in ("train", "val")}
    summary = {
        "schema_version": S.SCHEMA_VERSION,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        "val_pct": val_pct,
        "sessions": [{"name": ss.name, "mod_version": ss.mod_version, "steps": ss.steps,
                      "kept": len(ss.move), "dropped": dict(ss.dropped)} for ss in extracted],
        "skipped_sessions": skipped,
        "splits": {sp: split_summary(d) for sp, d in data.items()},
    }
    return data, summary


def split_summary(d: dict[str, np.ndarray]) -> dict:
    n = len(d["act/move"])
    mode = Counter(MODES[i] for i in d["mode"].tolist())
    return {
        "samples": n,
        "runs": [str(r) for r in d["runs"]],
        "modes": dict(mode),
        "move": _balance(d["act/move"], S.MOVE),
        "shoot": _balance(d["act/shoot"], S.SHOOT),
        "shoot_combat_only": _balance(d["act/shoot"][d["mode"] == 0], S.SHOOT),
    }


def _balance(a: np.ndarray, names: tuple[str, ...]) -> dict[str, float]:
    counts = np.bincount(a.astype(np.int64), minlength=len(names)) if len(a) else np.zeros(
        len(names), np.int64)
    total = max(int(counts.sum()), 1)
    return {name: round(int(c) / total, 4) for name, c in zip(names, counts, strict=True)}


# --------------------------------------------------------------------------- io

def save(out: Path, data: dict[str, dict[str, np.ndarray]], summary: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for split, arrays in data.items():
        np.savez_compressed(out / f"{split}.npz", **arrays)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(summary_markdown(summary), encoding="utf-8")


def load_split(path: Path | str) -> dict[str, np.ndarray]:
    """Load train.npz / val.npz with observations back in their schema dtypes."""
    with np.load(path) as z:
        d = {k: z[k] for k in z.files}
    if int(d["schema_version"]) != S.SCHEMA_VERSION:
        raise ValueError(f"{path} is schema v{int(d['schema_version'])}, code is "
                         f"v{S.SCHEMA_VERSION}: rebuild the dataset")
    for k, (_, dtype) in S.OBS_SPEC.items():
        d[f"obs/{k}"] = d[f"obs/{k}"].astype(dtype, copy=False)
    return d


def summary_markdown(s: dict) -> str:
    lines = [f"# BC dataset (schema v{s['schema_version']}, built {s['built']})", ""]
    lines += ["| split | samples | runs | combat | wait |", "|---|---|---|---|---|"]
    for sp, d in s["splits"].items():
        lines.append(f"| {sp} | {d['samples']} | {len(d['runs'])} | "
                     f"{d['modes'].get('combat', 0)} | {d['modes'].get('wait', 0)} |")
    for head in ("move", "shoot", "shoot_combat_only"):
        lines += ["", f"**{head}** (fraction of samples, train / val)", ""]
        names = list(s["splits"]["train"][head])
        lines.append("| " + " | ".join(names) + " |")
        lines.append("|" + "---|" * len(names))
        for sp in ("train", "val"):
            lines.append("| " + " | ".join(f"{s['splits'][sp][head][k]:.3f}" for k in names)
                         + " |")
    lines += ["", "## Sessions", "", "| session | mod | steps | kept | dropped |",
              "|---|---|---|---|---|"]
    for ss in s["sessions"]:
        dropped = ", ".join(f"{k} {v}" for k, v in sorted(ss["dropped"].items()))
        lines.append(f"| {ss['name']} | {ss['mod_version']} | {ss['steps']} | {ss['kept']} | "
                     f"{dropped} |")
    if s["skipped_sessions"]:
        lines += ["", "Skipped: " + "; ".join(f"{k} ({v})"
                                              for k, v in s["skipped_sessions"].items())]
    lines += ["", "Validation runs: " + (", ".join(s["splits"]["val"]["runs"]) or "none")]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Build a BC dataset from demo sessions")
    ap.add_argument("paths", nargs="+", type=Path,
                    help="session dirs, or folders of sessions (e.g. data/demos)")
    ap.add_argument("--name", default=None, help="output name under data/bc (default: timestamp)")
    ap.add_argument("--out-root", type=Path, default=OUT_ROOT)
    ap.add_argument("--val-pct", type=float, default=15.0, help="share of runs held out")
    ap.add_argument("--allow-old", action="store_true", help="include mod < 0.2 sessions")
    args = ap.parse_args(argv)

    sessions = find_sessions(args.paths)
    if not sessions:
        raise SystemExit("no sessions found")
    data, summary = build(sessions, args.val_pct, args.allow_old)
    out = args.out_root / (args.name or time.strftime("%Y%m%d-%H%M%S"))
    save(out, data, summary)
    print(summary_markdown(summary))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
