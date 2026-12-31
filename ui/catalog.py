"""What's on disk: sessions, eval results, training runs, BC datasets.

Everything here reads the folders the CLI tools already write; nothing new is
stored except a per-session `.ui_summary.json` cache (see ui/analysis.py).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from eval.counting import succeeded
from eval.suite_id import eval_name, suite_of
from eval.triage import find_session, list_sessions
from tools.names import copy_of, find, same_folder, stamp_of
from ui.commands import ROOT

SESSION_KINDS = ("demos", "agent", "eval", "takeover", "human")
TS = re.compile(r"^(\d{8})-(\d{6})")


def rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def _when(name: str) -> str:
    m = TS.match(name)
    if not m:
        return ""
    d, t = m.groups()
    return f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}"


def resolve(relpath: str, roots: tuple[str, ...]) -> Path:
    """A path from the browser, checked to lie under one of `roots`."""
    p = find(ROOT / relpath).resolve()          # links and old jobs use the shorter names
    for r in roots:
        base = (ROOT / r).resolve()
        if p == base or base in p.parents:
            return p
    raise ValueError(f"{relpath} is outside {roots}")


# ---------------------------------------------------------------- sessions

def session_dirs() -> list[Path]:
    out = []
    for kind in SESSION_KINDS:
        root = ROOT / "data" / kind
        if root.exists():
            out += [d for d in root.iterdir() if d.is_dir() and (d / "raw.jsonl.gz").exists()
                    or d.is_dir() and any(d.glob("chunk_*.npz"))]
    return sorted(out, key=lambda d: d.name, reverse=True)


def schema_of(session: Path) -> int | None:
    chunks = sorted(session.glob("chunk_*.npz"))
    if not chunks:
        return None
    try:
        with np.load(chunks[0]) as z:
            return int(z["schema_version"])
    except (OSError, KeyError, ValueError):
        return None


def session_entry(d: Path) -> dict:
    from ui import analysis  # avoid a cycle at import time
    raw = d / "raw.jsonl.gz"
    chunks = list(d.glob("chunk_*.npz"))
    size = sum(f.stat().st_size for f in chunks) + (raw.stat().st_size if raw.exists() else 0)
    return {
        "kind": d.parent.name, "name": d.name, "path": rel(d), "when": _when(d.name),
        "size_mb": round(size / 1e6, 1), "chunks": len(chunks), "schema": schema_of(d),
        "reencoded": copy_of(d) is not None, "has_raw": raw.exists(),
        "summary": analysis.cached_summary(d),
    }


def _listed() -> dict[str, list]:
    """The folders `find_session` looks in, read once for a whole page of evals."""
    return {kind: list_sessions(ROOT / "data" / kind) for kind in ("eval", "demos")}


def sessions() -> list[dict]:
    listed, dirs = _listed(), eval_dirs()
    logged = {find_session(d, ROOT / "data" / kind, listed=listed[kind]) for kind in listed
              for d in dirs if (kind == "demos") == ("-human" in d.name)}
    return [{**session_entry(d), "has_results": d in logged} for d in session_dirs()]


# ---------------------------------------------------------------- evals

def eval_dirs() -> list[Path]:
    out = []
    res = ROOT / "eval" / "results"
    if res.exists():
        out += [d for d in res.iterdir() if (d / "results.jsonl").exists()]
    base = ROOT / "eval" / "baselines"
    if base.exists():
        out += [d for d in base.glob("*/*") if (d / "results.jsonl").exists()]
    return out


def read_results(d: Path) -> list[dict]:
    lines = (d / "results.jsonl").read_text(encoding="utf-8").splitlines()
    out = []
    for ln in lines:
        if ln.strip():
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
    return out


UNSCORED = ("empty", "setup_failed", "retried")


def eval_entry(d: Path, listed: dict[str, list] | None = None) -> dict:
    rs = read_results(d)
    summary = d / "summary.md"
    text = summary.read_text(encoding="utf-8") if summary.exists() else ""
    commit = re.search(r"commit `([^`]+)`", text)
    title = re.search(r"^# (.+)$", text, re.M)
    room = any("challenge" in r for r in rs)
    scored = [r for r in rs if r.get("outcome") not in UNSCORED]
    k = sum(succeeded(r) for r in scored)
    hpr = [r.get("hits_per_room", 0) for r in scored]
    players = {r.get("player", "bot") for r in rs} or {"bot"}
    fighter = next((r.get("low_level") for r in rs if r.get("low_level")), None)
    is_base = d.parent.parent.name == "baselines"
    kind = "demos" if players == {"human"} else "eval"
    found = find_session(d, ROOT / "data" / kind, listed=listed[kind] if listed else None)
    session = rel(found) if found and not is_base else None
    return {
        "name": d.name, "path": rel(d), "when": _when(d.name),
        "group": f"baseline: {d.parent.name}" if is_base else "results",
        "kind": "rooms" if room else "floors",
        "suite": suite_of(rs),   # room suite name; None for floor evals
        "eval": eval_name(d, rs),
        "title": title.group(1) if title else "",
        "player": "/".join(sorted(players)),
        # Human runs also record the (idle) bot's low level: the player wins.
        "fighter": "human" if players == {"human"} else (fighter or "scripted"),
        "commit": commit.group(1) if commit else "",
        "n": len(scored), "k": k, "total": len(rs),
        "hpr": round(sum(hpr) / len(hpr), 2) if hpr else None,
        "wall_min": round(sum(r.get("wall_s", 0) for r in rs) / 60, 1),
        "session": session, "has_summary": bool(text),
    }


def evals() -> list[dict]:
    listed = _listed()
    return sorted((eval_entry(d, listed) for d in eval_dirs()),
                  key=lambda e: (e["group"] != "results", e["name"]), reverse=False)


def unique_evals(entries: list[dict] | None = None) -> list[dict]:
    """Each run once: a baseline is a copy of a results folder (the baseline wins)."""
    out, seen = [], set()
    for e in sorted(entries if entries is not None else evals(),
                    key=lambda e: e["group"] == "results"):
        if not any(same_folder(n, e["name"]) for n in seen):
            seen.add(e["name"])
            out.append(e)
    return out


# ---------------------------------------------------------------- training

def algo_of(cfg: dict) -> str:
    """"ppo" (train.ppo writes a [ppo] section) or "bc"."""
    return "ppo" if "ppo" in cfg else "bc"


def _last_line(p: Path) -> dict:
    if not p.exists():
        return {}
    for ln in reversed(p.read_text(encoding="utf-8").splitlines()):
        if ln.strip():
            try:
                return json.loads(ln)
            except json.JSONDecodeError:
                return {}
    return {}


BEST_SIM = re.compile(r"Best sim eval.*?clear ([\d.]+)%, ([\d.]+) hits per room")


def run_entry(d: Path) -> dict:
    cfg = _json(d / "config.json") or {}
    res = _json(d / "result.json") or {}
    metrics = d / "metrics.jsonl"
    epochs = sum(1 for ln in metrics.read_text(encoding="utf-8").splitlines()
                 if ln.strip()) if metrics.exists() else 0
    val = res.get("val", {})
    algo = algo_of(cfg)
    ppo = {}
    if algo == "ppo":
        last = _last_line(metrics)
        summary = d / "summary.md"
        best = BEST_SIM.search(summary.read_text(encoding="utf-8")) if summary.exists() else None
        ppo = {"steps": last.get("steps"), "clear_rate": last.get("clear_rate"),
               "hits_per_ep": last.get("hits_per_ep"), "death_rate": last.get("death_rate"),
               "target_steps": cfg.get("ppo", {}).get("total_steps"),
               "init": cfg.get("ppo", {}).get("init"),
               "best_clear": float(best.group(1)) / 100 if best else None,
               "best_hpr": float(best.group(2)) if best else None,
               "best": rel(d / "best.npz") if (d / "best.npz").exists() else None}
    return {
        "name": d.name, "path": rel(d), "algo": algo, "ppo": ppo,
        "mtime": (d / "config.json").stat().st_mtime if (d / "config.json").exists() else 0,
        "data": cfg.get("data", {}).get("path"),
        "epochs": epochs, "best_epoch": res.get("best_epoch"),
        "val_loss": val.get("loss"),
        "move_bal": val.get("move", {}).get("balanced_accuracy"),
        "shoot_bal": val.get("shoot", {}).get("balanced_accuracy"),
        "start_recall": val.get("starts", {}).get("start_recall"),
        "policy": rel(d / "policy.npz") if (d / "policy.npz").exists() else None,
        "finished": bool(res),
    }


def runs() -> list[dict]:
    root = ROOT / "runs"
    if not root.exists():
        return []
    out = [run_entry(d) for d in root.iterdir() if d.is_dir() and (d / "config.json").exists()]
    return sorted(out, key=lambda r: r["mtime"], reverse=True)


def fighters() -> list[dict]:
    """Everyone who can play: human, scripted, and every training run (archived
    ones too: old sessions and evals still name them), newest run first."""
    out = [{"name": "human", "algo": "human", "mtime": 0, "archived": False},
           {"name": "scripted", "algo": "scripted", "mtime": 0, "archived": False}]
    seen = {"human", "scripted"}
    root = ROOT / "runs"
    found = []
    if root.exists():
        for cfg in list(root.glob("*/config.json")) + list(root.glob("_archive/*/*/config.json")):
            d = cfg.parent
            found.append({"name": d.name, "algo": algo_of(_json(cfg) or {}),
                          "mtime": cfg.stat().st_mtime, "archived": "_archive" in d.parts})
    for f in sorted(found, key=lambda f: (f["archived"], -f["mtime"])):
        if f["name"] not in seen:
            seen.add(f["name"])
            out.append(f)
    return out


def run_detail(name: str) -> dict:
    d = resolve(f"runs/{name}", ("runs",))
    metrics = []
    mf = d / "metrics.jsonl"
    if mf.exists():
        for ln in mf.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                try:
                    metrics.append(json.loads(ln))
                except json.JSONDecodeError:
                    pass
    summary = d / "summary.md"
    return {**run_entry(d), "config": _json(d / "config.json"), "result": _json(d / "result.json"),
            "metrics": metrics,
            "summary": summary.read_text(encoding="utf-8") if summary.exists() else "",
            "evals": [e for e in evals() if e["fighter"] == d.name]}   # name: maybe _archive/...


def datasets() -> list[dict]:
    root = ROOT / "data" / "bc"
    if not root.exists():
        return []
    return [dataset_entry(d) for d in sorted(root.iterdir(), reverse=True)
            if d.is_dir() and not d.name.startswith("_")]      # _archive: ui.archived


def dataset_entry(d: Path) -> dict:
    s = _json(d / "summary.json") or {}
    md = d / "summary.md"
    return {"name": d.name, "path": rel(d), "built": s.get("built"),
            "schema": s.get("schema_version"),
            "sessions": [x.get("name") for x in s.get("sessions", [])],
            "samples": {k: sum(x.get("samples", {}).get(k, 0) for x in s.get("sessions", []))
                        for k in ("train", "val")},
            "summary": md.read_text(encoding="utf-8") if md.exists() else ""}


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------- forms

def options() -> dict[str, list[str]]:
    """Dynamic choices for command parameters (Param.source)."""
    suites = sorted(rel(p) for p in (ROOT / "eval" / "suites").glob("*.toml"))
    sess = [rel(d) for d in session_dirs()]
    demos = (["data/demos", "data/takeover"]
             + [s for s in sess if s.startswith(("data/demos/", "data/takeover/"))])
    return {
        "suites": suites,
        "policies": [p for r in runs() for p in (r["ppo"].get("best"), r["policy"]) if p],
        "sessions": sess,
        "demo_paths": demos,
        "evals": [rel(d) for d in sorted(eval_dirs(), key=lambda d: d.name, reverse=True)],
        "datasets": [d["path"] for d in datasets()],
        "labels": labels(),
    }


def labels() -> dict[str, str]:
    """What people call a session or results folder, for the lists of command forms: fighter and
    eval, when, and how much is in it. From results.jsonl, so old short names are explained too."""
    from ui.groups import rows_of, split_fighter
    out: dict[str, str] = {}
    of: dict[str, list[str]] = {}
    listed = _listed()
    for d in eval_dirs():
        rs = rows_of(d)
        if not rs:
            continue
        human = rs[0].get("player") == "human"
        who = "human" if human else split_fighter(rs[0].get("low_level"))
        what = eval_name(d, rs) or "?"
        room = "challenge" in rs[0]
        layer = "" if room else ", strategy layer on" if rs[0].get("abilities") else ""
        text = f"{who} · {what}{layer} · {_when(d.name)} · {len(rs)} {'rooms' if room else 'runs'}"
        out[rel(d)] = text + (" · baseline" if d.parent.parent.name == "baselines" else "")
        kind = "demos" if human else "eval"
        s = find_session(d, ROOT / "data" / kind, listed=listed[kind])
        if s and d.parent.parent.name != "baselines":
            of.setdefault(rel(s), []).append(text)
    for s in session_dirs():
        texts = of.get(rel(s))
        if texts:
            out[rel(s)] = texts[0] + (f" (+{len(texts) - 1} more)" if len(texts) > 1 else "")
        else:
            rest = s.name[len(stamp_of(s.name)):].strip("-").replace("-", " ")
            out[rel(s)] = " · ".join(x for x in (rest or s.parent.name, _when(s.name)) if x)
    return out


# ---------------------------------------------------------------- job outputs

WATCH = (("data/demos", "session"), ("data/agent", "session"), ("data/eval", "session"),
         ("data/takeover", "session"),
         ("eval/results", "eval"), ("runs", "run"), ("data/bc", "dataset"))


def snapshot() -> dict[str, float]:
    """Paths a job may create, with mtimes, to report what it produced."""
    snap: dict[str, float] = {}
    for root, _ in WATCH:
        r = ROOT / root
        if r.exists():
            for d in r.iterdir():
                if d.is_dir() and not d.name.startswith("_"):   # _archive isn't an output
                    snap[rel(d)] = d.stat().st_mtime
    files = [*(ROOT / "eval" / "suites").glob("*.toml"), ROOT / "eval" / "catalog" / "catalog.json"]
    for f in files:
        if f.exists():
            snap[rel(f)] = f.stat().st_mtime
    return snap


def new_outputs(before: dict[str, float], after: dict[str, float]) -> list[dict]:
    out = []
    for path, mtime in sorted(after.items()):
        if path in before and before[path] >= mtime:
            continue
        kind = next((k for root, k in WATCH if path.startswith(root + "/")), "file")
        if kind != "file" and path in before:
            continue    # an existing folder touched (e.g. a new file inside a run): not new
        out.append({"kind": kind, "path": path})
    return out
