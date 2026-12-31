"""Checkpoint ledger (SPEC §16 M5): every policy, where it came from, and how it did.

    python -m eval.ledger                  # -> eval/ledger.md (tracked), also printed
    python -m eval.ledger --out <file>

Reads what the tools already write, nothing new:
- runs/<run>/config.json, metrics.jsonl, result.json: kind (BC or PPO), the policy
  it started from (`ppo.init` / `train.init`), its data, the commit, and its best
  sim eval (PPO: on the sim it trained on, so not comparable across sim versions;
  `train.sim_eval` compares runs on the same rooms) or BC val accuracy.
- eval/results/*/results.jsonl and eval/baselines/*/*/results.jsonl: real-game
  room-suite and floor-suite results pooled per policy (`low_level`) and per
  challenge set, since "first 10" and "all 50" can't be pooled together.
  Assisted results (takeover or F5 human steps) and human runs are left out: they
  don't measure the bot.

The sim/real check ranks the policies that have both a `train.sim_eval` result
(the latest eval/sim_evals/*.json: every policy on the same sim rooms) and real
results on the same challenge set, by hits per room and by clear rate (Kendall's
tau). That is the M4 exit check "do sim and real rankings agree", redone whenever
either side changes. Each run's own training-sim eval isn't used for it: runs
trained on different sim versions saw different rooms.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from eval.counting import succeeded
from eval.suite_id import suite_of

ROOT = Path(__file__).resolve().parents[1]
UNSCORED = ("empty", "setup_failed", "retried")


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _jsonl(p: Path) -> list[dict]:
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


# --------------------------------------------------------------------------- runs

def run_info(d: Path) -> dict:
    cfg = _json(d / "config.json") or {}
    kind = "ppo" if "ppo" in cfg else "bc"
    git = cfg.get("git") or {}
    info = {"name": d.name, "kind": kind,
            "commit": (git.get("commit", "")[:7] + ("*" if git.get("dirty") else "")) or "-",
            "created": time.strftime("%Y-%m-%d %H:%M",
                                     time.localtime((d / "config.json").stat().st_mtime))}
    if kind == "ppo":
        info["parent"] = _parent(cfg["ppo"].get("init"))
        info["data"] = "sim " + _sim_brief(cfg.get("sim", {}))
        evals = [r for r in _jsonl(d / "metrics.jsonl") if "eval_clear_rate" in r]
        if evals:
            best = max(evals, key=lambda r: (r["eval_clear_rate"], -r["eval_hits_per_room"]))
            info["sim"] = {"clear": best["eval_clear_rate"], "hits": best["eval_hits_per_room"],
                           "deaths": best.get("eval_death_rate"),
                           "steps": evals[-1].get("steps")}
    else:
        tc = cfg.get("train", {})
        info["parent"] = _parent(tc.get("init"))
        info["data"] = str(cfg.get("data", {}).get("path", "-"))
        if tc.get("correction_weight", 1.0) != 1.0:
            info["data"] += f" (corrections x{tc['correction_weight']:g})"
        res = _json(d / "result.json") or {}
        val = res.get("val") or {}
        if val:
            info["val"] = {"move": val.get("move", {}).get("accuracy"),
                           "shoot": val.get("shoot", {}).get("accuracy")}
    return info


def _parent(init) -> str:
    if not init:
        return "scratch"
    p = Path(str(init))
    return p.parent.name if p.suffix == ".npz" else p.name


def _sim_brief(sim: dict) -> str:
    keys = ("n_enemies", "max_steps")
    parts = [f"{k}={sim[k]}" for k in keys if k in sim]
    return ", ".join(parts) if parts else "defaults"


def runs(root: Path = ROOT / "runs") -> dict[str, dict]:
    if not root.exists():
        return {}
    return {d.name: run_info(d) for d in sorted(root.iterdir())
            if d.is_dir() and d.name != "_archive" and (d / "config.json").exists()}


# --------------------------------------------------------------------------- results

def result_dirs(roots: tuple[Path, ...] = (ROOT / "eval" / "baselines",
                                           ROOT / "eval" / "results")) -> list[Path]:
    """Every results dir, once: baselines are copies of results dirs (same name), and
    the baseline copy wins."""
    by_name: dict[str, Path] = {}
    for root in roots:
        if root.exists():
            for p in sorted(root.rglob("results.jsonl")):
                if "_archive" not in p.parts:
                    by_name.setdefault(p.parent.name, p.parent)
    return [by_name[k] for k in sorted(by_name)]


def latest_sim_eval(root: Path = ROOT / "eval" / "sim_evals") -> tuple[str, dict] | None:
    """(file name, {policy name: row}) from the newest train.sim_eval output."""
    files = sorted(root.glob("*.json")) if root.exists() else []
    if not files:
        return None
    d = _json(files[-1]) or {}
    return files[-1].name, {r["name"]: r for r in d.get("policies", [])}


def _assisted(rows: list[dict]) -> bool:
    return any(r.get("player") == "human" or (r.get("human_steps") or 0) > 0 for r in rows)


def pool_results(dirs: list[Path]) -> tuple[dict, dict, list[str]]:
    """(room groups, floor groups, skipped dirs). A room group is keyed by
    (policy, challenge set label); a floor group by (policy, seeds)."""
    rooms: dict[tuple, dict] = {}
    floors: dict[tuple, dict] = {}
    skipped = []
    for d in dirs:
        rows = _jsonl(d / "results.jsonl")
        if not rows:
            continue
        if _assisted(rows) or d.name.endswith("-takeover"):
            skipped.append(d.name)
            continue
        policy = rows[0].get("low_level") or "scripted"
        scored = [r for r in rows if r.get("outcome") not in UNSCORED]
        if "challenge" in rows[0]:
            ids = sorted({r["challenge"] for r in rows})
            label = (f"{ids[0]}-{ids[-1]} ({len(ids)})" if ids else "-")
            label = f"{suite_of(rows)}: {label}"
            g = rooms.setdefault((policy, label), {"rows": [], "dirs": []})
        else:
            g = floors.setdefault((policy, len(rows)), {"rows": [], "dirs": []})
        g["rows"] += scored
        g["dirs"].append(d.name)
    return rooms, floors, skipped


def room_stats(rows: list[dict]) -> dict:
    def ok(rs):
        return sum(r["outcome"] == "success" for r in rs)
    normal = [r for r in rows if not r.get("boss")]
    boss = [r for r in rows if r.get("boss")]
    return {"n": len(rows), "cleared": ok(rows), "normal": (ok(normal), len(normal)),
            "boss": (ok(boss), len(boss)),
            "hits": statistics.mean(r.get("hits_total", 0) for r in rows) if rows else 0.0,
            "deaths": sum(r["outcome"] == "death" for r in rows),
            "timeouts": sum(r["outcome"] == "timeout" for r in rows)}


# --------------------------------------------------------------------------- ranking

def kendall_tau(a: list[float], b: list[float]) -> float | None:
    n = len(a)
    if n < 3:
        return None
    conc = disc = 0
    for i in range(n):
        for j in range(i + 1, n):
            s = (a[i] - a[j]) * (b[i] - b[j])
            conc += s > 0
            disc += s < 0
    pairs = conc + disc
    return (conc - disc) / pairs if pairs else None


# --------------------------------------------------------------------------- report

def _f(x, fmt="{:.2f}") -> str:
    return "-" if x is None else fmt.format(x)


def ledger_markdown(rs: dict[str, dict], rooms: dict, floors: dict, skipped: list[str],
                    sim_eval: tuple[str, dict] | None = None) -> str:
    lines = ["# Checkpoint ledger", "",
             f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `python -m eval.ledger`. "
             "Real-game results are the source of truth; sim numbers are each run's own "
             "training sim (not comparable across sim versions).", "",
             "## Policies", "",
             "| policy | kind | from | data / sim | commit | sim eval: clear / hits / deaths "
             "| BC val: move / shoot |",
             "|---|---|---|---|---|---|---|"]
    for name, r in sorted(rs.items(), key=lambda kv: kv[1]["created"]):
        sim, val = r.get("sim"), r.get("val")
        sim_s = (f"{sim['clear']:.1%} / {sim['hits']:.2f} / {_f(sim['deaths'], '{:.1%}')}"
                 if sim else "-")
        val_s = f"{_f(val['move'], '{:.3f}')} / {_f(val['shoot'], '{:.3f}')}" if val else "-"
        lines.append(f"| `{name}` | {r['kind']} | {r['parent']} | {r['data']} | "
                     f"{r['commit']} | {sim_s} | {val_s} |")

    by_set: dict[str, list] = defaultdict(list)
    for (policy, label), g in rooms.items():
        by_set[label].append((policy, room_stats(g["rows"]), g["dirs"]))
    lines += ["", "## Room suite (real game)", "",
              "Pooled over runs; normal and boss as cleared/played.", ""]
    for label in sorted(by_set, key=lambda s: (-len(s), s)):
        lines += [f"### Challenges {label}", "",
                  "| policy | runs | cleared | normal | boss | hits/room | deaths | timeouts |",
                  "|---|---|---|---|---|---|---|---|"]
        entries = sorted(by_set[label], key=lambda e: (-e[1]["cleared"] / max(e[1]["n"], 1),
                                                       e[1]["hits"]))
        for policy, st, dirs in entries:
            lines.append(f"| `{policy}` | {len(dirs)} | {st['cleared']}/{st['n']} "
                         f"({st['cleared'] / max(st['n'], 1):.0%}) | "
                         f"{st['normal'][0]}/{st['normal'][1]} | {st['boss'][0]}/{st['boss'][1]} | "
                         f"{st['hits']:.2f} | {st['deaths']} | {st['timeouts']} |")
        if sim_eval:
            fname, sims = sim_eval
            both = [(sims[p], st) for p, st, _ in entries if p in sims]
            tau_h = kendall_tau([s["hits_per_room"] for s, _ in both],
                                [st["hits"] for _, st in both])
            tau_c = kendall_tau([s["clear_rate"] for s, _ in both],
                                [st["cleared"] / max(st["n"], 1) for _, st in both])
            if tau_h is not None:
                lines += ["", f"Sim (`{fname}`) vs real over {len(both)} policies, Kendall's tau "
                              f"(+1 = same order): hits per room {tau_h:+.2f}, clear rate "
                              f"{_f(tau_c, '{:+.2f}')}."]
        lines.append("")

    if floors:
        lines += ["## Floor suite (real game)", "",
                  "| policy | seeds per run | runs | success | hits/room |",
                  "|---|---|---|---|---|"]
        for (policy, seeds), g in sorted(floors.items()):
            rows = g["rows"]
            ok = sum(succeeded(r) for r in rows)
            hits = statistics.mean(r.get("hits_per_room", 0) for r in rows) if rows else 0
            lines.append(f"| `{policy}` | {seeds} | {len(g['dirs'])} | {ok}/{len(rows)} | "
                         f"{hits:.2f} |")
        lines.append("")
    if skipped:
        lines += [f"Left out (assisted or human): {', '.join(skipped)}", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Every policy and how it did, in one table")
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "ledger.md")
    args = ap.parse_args(argv)
    rooms, floors, skipped = pool_results(result_dirs())
    text = ledger_markdown(runs(), rooms, floors, skipped, latest_sim_eval())
    args.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
