"""Eval results as the dashboard shows them: one group per bot, eval and version of the code.

An eval that was interrupted, or repeated, is several results folders. They belong together when
the same fighter played the same suite with the same strategy setting on the same commit. A
baseline in eval/baselines is a copy of a results folder and counts once.

- `groups`: every group with its headline numbers, from results.jsonl only (fast).
- `compare`: two groups by the rule of eval/protocols.toml (eval/verdict.py), and what to keep in
  mind when reading it.
- `why`: where the health went, for one group or two, from the logs (eval/run_report.py). The
  first pass over a long log takes a while, so the page asks for it apart.
- `checks`: what a fighter has been through and what can still be run.
- `live`: the queue's unfinished jobs so far, and the run each game is in now.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from eval import evalq, gauntlet, paired
from eval import verdict as V
from eval.aggregate import UNSCORED, fisher_p, perm_p
from eval.counting import boss_fights, succeeded
from eval.suite_id import eval_name, known_suites
from eval.triage import find_session
from tools.names import same_folder
from ui import catalog
from ui.commands import COMMANDS

NO_ABILITIES = "-no-abilities"
OPTIONS = ("-beams", "-release", "-shield", "-standoff")
MIN_PAIRS = 10                   # as eval/budget.py: fewer shared seeds are no paired test
REACH = (4, 6, 8, 10)


# --------------------------------------------------------------------------- reading

@lru_cache(maxsize=512)
def _read(path: str, _mtime: float, _size: int) -> tuple[dict, ...]:
    return tuple(catalog.read_results(Path(path)))


def rows_of(d: Path) -> list[dict]:
    st = (d / "results.jsonl").stat()
    return list(_read(str(d), st.st_mtime, st.st_size))


def _commit(d: Path) -> str:
    p = d / "summary.md"
    m = re.search(r"commit `([^`]+)`", p.read_text(encoding="utf-8")) if p.exists() else None
    return m.group(1) if m else ""


def split_fighter(low_level: str | None) -> str:
    """The fighter's own name: the strategy setting is a column of its own."""
    return (low_level or "scripted").removesuffix(NO_ABILITIES)


def group_id(ev: str, fighter: str, layer: bool | None, commit: str) -> str:
    return "~".join([ev, fighter, {True: "layer", False: "plain", None: "rooms"}[layer], commit])


def results_dirs() -> list[Path]:
    """Every results folder once: the baseline's copy wins."""
    dirs = catalog.eval_dirs()
    base = [d for d in dirs if d.parent.parent.name == "baselines"]
    return base + [d for d in dirs if d not in base
                   and not any(same_folder(b.name, d.name) for b in base)]


def _collect(store: evalq.Store) -> dict[str, dict]:
    out: dict[str, dict] = {}
    # A job of the queue is one eval, also when it was moved to newer code on the way or its
    # first part was cut short and left no summary.
    commits = {d: j.get("commit", "") for j in store.jobs() for d in j["results"]}
    trials = {d for j in store.jobs() if j["protocol"] == "trial" for d in j["results"]}
    for d in results_dirs():
        rows = rows_of(d)
        if not rows or catalog.rel(d) in trials:       # the same seeds again, only to try the code
            continue
        ev = eval_name(d, rows) or "unknown"
        commit = commits.get(catalog.rel(d)) or _commit(d)
        rooms = "challenge" in rows[0]
        parts: dict[tuple, list[tuple[int, dict]]] = defaultdict(list)
        for i, r in enumerate(rows):
            human = r.get("player") == "human"
            who = "human" if human else split_fighter(r.get("low_level"))
            parts[who, None if rooms else bool(r.get("abilities", False))].append((i, r))
        for (who, layer), rs in parts.items():
            gid = group_id(ev, who, layer, commit)
            g = out.setdefault(gid, {"id": gid, "eval": ev, "fighter": who, "layer": layer,
                                     "commit": commit, "dirs": [], "rows": []})
            g["dirs"].append(d)
            g["rows"] += [(d, i, r) for i, r in rs]
    for g in out.values():
        g["dirs"].sort(key=lambda d: d.name[:15])
        g["rows"].sort(key=lambda x: (x[0].name[:15], x[1]))
        g["kind"] = ("gauntlet" if "gauntlet" in g["rows"][0][2] else
                     "floors" if g["layer"] is not None else "rooms")
    return out


# --------------------------------------------------------------------------- numbers

def _mean(xs) -> float | None:
    xs = list(xs)
    return float(np.mean(xs)) if xs else None


def _interval(xs: list[float]) -> list[float] | None:
    return list(paired.bootstrap_ci(np.array(xs, float))) if len(xs) > 1 else None


def played(g: dict) -> list[dict]:
    if g["kind"] == "floors":
        return [r for *_, r in g["rows"] if r["outcome"] not in V.NOT_PLAYED]
    return [r for *_, r in g["rows"] if r["outcome"] not in UNSCORED]


def _gauntlets(g: dict) -> list[gauntlet.Played]:
    return [p for ps in gauntlet.load(g["dirs"]).values() for p in ps]


def numbers(g: dict) -> dict:
    """The headline (`main`, with a 95% interval) and what goes with it."""
    rs = played(g)
    n = len(rs)
    if g["kind"] == "floors":
        stages = [int(r["stage_reached"]) for r in rs]
        rooms = sum(r.get("rooms_entered", 0) for r in rs)
        lost = sum(r.get("half_hearts_lost", 0) for r in rs)
        top = max(stages, default=0)
        return {"n": n, "unit": "runs", "main": _mean(stages), "ci": _interval(stages),
                "reached": {s: sum(x >= s for x in stages) for s in range(1, top + 1)},
                "best": top,
                "wins": (sum(succeeded(r) for r in rs)
                         if g["eval"] == "endless" else None),
                "stuck": sum(r["outcome"] in ("stuck", "timeout") for r in rs),
                "rooms_per_run": rooms / n if n else None,
                "lost_per_10": 10 * lost / rooms if rooms else None}
    if g["kind"] == "gauntlet":
        try:
            ps = _gauntlets(g)
        except SystemExit:                       # two versions of the suite in one group
            ps = []
        cleared = [p.cleared for p in ps]
        return {"n": len(ps), "unit": "gauntlets", "main": _mean(cleared),
                "ci": _interval(cleared),
                "reached": {k: sum(c >= k for c in cleared)
                            for k in range(1, len(gauntlet.LEGS) + 1)},
                "finished": _mean(p.ended == "success" for p in ps),
                "lost_per_room": _mean(v for p in ps for v in p.lost.values())}
    hits = [r.get("hits_total", 0) for r in rs]
    boss = [r for r in rs if r.get("boss")]
    return {"n": n, "unit": "rooms", "main": _mean(hits), "ci": _interval(hits),
            "cleared": sum(r["outcome"] == "success" for r in rs),
            "boss_n": len(boss), "boss_cleared": sum(r["outcome"] == "success" for r in boss)}


def _when(d: Path) -> str:
    return catalog._when(d.name)


def _old_suite(g: dict) -> bool:
    """Played on an earlier version of a suite that has kept its name."""
    now = known_suites().get(g["eval"])
    fps = {r.get("suite_fp") for *_, r in g["rows"]} - {None}
    return g["kind"] != "floors" and now is not None and bool(fps) and fps != {now[0]}


def _entry(g: dict, jobs: dict[str, dict]) -> dict:
    job = next((jobs[p] for d in g["dirs"] if (p := catalog.rel(d)) in jobs), None)
    return {**{k: g[k] for k in ("id", "eval", "fighter", "layer", "commit", "kind")},
            "paths": [catalog.rel(d) for d in g["dirs"]],
            "first": _when(g["dirs"][0]), "last": _when(g["dirs"][-1]),
            "baseline": any(d.parent.parent.name == "baselines" for d in g["dirs"]),
            "hours": round(sum(r.get("wall_s", 0) for *_, r in g["rows"]) / 3600, 1),
            "job": job, "old_suite": _old_suite(g), **numbers(g)}


def _open_jobs(store: evalq.Store) -> dict[str, dict]:
    """Results folder -> the unfinished job that plays into it."""
    return {d: {"id": j["id"], "status": j["status"], "done": j["done"], "units": j["units"]}
            for j in store.jobs() if j["status"] in evalq.OPEN for d in j["results"]}


def groups(store: evalq.Store) -> list[dict]:
    jobs = _open_jobs(store)
    return sorted((_entry(g, jobs) for g in _collect(store).values()),
                  key=lambda e: (e["last"], e["id"]), reverse=True)


def get(gid: str, store: evalq.Store) -> dict:
    g = _collect(store).get(gid)
    if g is None:
        raise KeyError(gid)
    return g


def detail(gid: str, store: evalq.Store) -> dict:
    """One group with every run (or room) and the sessions they were logged in."""
    g = get(gid, store)
    sessions = {}
    for d in g["dirs"]:
        root = "demos" if g["fighter"] == "human" else "eval"
        s = find_session(d, catalog.ROOT / "data" / root)
        sessions[d] = catalog.rel(s) if s else None
    keep = ("seed", "challenge", "outcome", "stage_reached", "rooms_entered", "hits_total",
            "half_hearts_lost", "wall_s", "boss", "leg", "gauntlet", "goto", "depth", "run_seed")
    return {**_entry(g, _open_jobs(store)),
            "sessions": list(dict.fromkeys(s for s in sessions.values() if s)),
            "rows": [{"path": catalog.rel(d), "row": i, "session": sessions[d],
                      **{k: r[k] for k in keep if k in r}} for d, i, r in g["rows"]]}


def moment(path: Path, row: int) -> dict:
    """Where a run (a row of results.jsonl) starts in its session's log."""
    from ui import analysis
    rows = rows_of(path)
    human = rows[row].get("player") == "human"
    session = find_session(path, catalog.ROOT / "data" / ("demos" if human else "eval"))
    if session is None:
        raise KeyError("no log of this run")

    def seed(r: dict) -> str:
        return str(r.get("run_seed") or r["seed"]).replace(" ", "").upper()

    want = seed(rows[row])
    eps = [e for e in analysis.analyze(session)["episodes"]
           if str(e.get("seed") or "").replace(" ", "").upper() == want]
    eps = [e for e in eps if e.get("stage")] or eps     # not the restarts between runs
    if not eps:
        raise KeyError("this run isn't in the log")
    # The same seed again (retries, gauntlet rooms of one run): the n-th time, or the last.
    nth = sum(seed(r) == want for r in rows[:row])
    return {"session": catalog.rel(session), "step": eps[min(nth, len(eps) - 1)]["start"]}


# --------------------------------------------------------------------------- the queue, live

LATEST = 5                       # the newest runs (rooms) shown per job


def _last_decision(session: Path) -> dict:
    """The newest whole line of a session's decisions.jsonl, without reading all of it."""
    with open(session / "decisions.jsonl", "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - 65536))
        lines = f.read().split(b"\n")[:-1]           # the last one may be half written
    for x in reversed(lines):
        try:
            return json.loads(x)
        except ValueError:
            continue
    return {}


def _now(status: str, results: Path, session: Path | None) -> dict:
    """The run being played: from the bot's status line, and on floors the stage and health at
    its last choice of where to go."""
    out: dict = {}
    if m := re.search(r"updates/s\s+([\d.]+)", status):
        out["fps"] = float(m[1])
    if m := re.search(r"seed (\d+)(?:/\d+)? (\w{4} \w{4})", status):
        out |= {"what": m[2], "nr": int(m[1])}
    elif m := re.search(r"\b(\S+) \d+/\d+ (BOSS|room) depth", status):
        out |= {"what": m[1], "boss": m[2] == "BOSS"}
    if m := re.search(r"\bhits ((?:\w+:\d+,?)+|\d+)", status):
        out["hits"] = sum(int(x) for x in re.findall(r"\d+", m[1]))
    if m := re.search(r"\bplay/(\w+)", status):
        out["doing"] = m[1]
    try:
        # Older than the last result: it was made in the run before this one.
        rows = results / "results.jsonl"
        if session and "nr" in out and not (rows.exists() and rows.stat().st_mtime
                                            > (session / "decisions.jsonl").stat().st_mtime):
            state = _last_decision(session).get("state", {})
            out |= {k: state[k] for k in ("stage", "health") if k in state}
    except OSError:                              # no choice made yet
        pass
    return out


def live(store: evalq.Store) -> dict[str, dict]:
    """Job id -> what an unfinished job has so far. Only its own folders, so it's quick enough
    to ask for every few seconds. `now` is there while a game plays the job."""
    runners = {n: store.runner(n) for n in evalq.games.PORTS}
    out = {}
    for j in store.jobs():
        p = store.conf["protocol"].get(j["protocol"])
        if p is None or j["status"] not in evalq.OPEN or not j["results"]:
            continue
        dirs = [store.root / d for d in j["results"]]
        having = [d for d in dirs if (d / "results.jsonl").exists()]
        rows = [(d, i, r) for d in having for i, r in enumerate(rows_of(d))]
        kind = ("gauntlet" if p["measure"] == "gauntlet" else
                "rooms" if p["runner"] == "rooms" else "floors")
        g = {"kind": kind, "dirs": having, "rows": rows, "eval": p["suite"]}
        e = {"kind": kind, "group": None, "layer": None, **numbers(g)}
        if rows:
            d, _, r = rows[0]
            e["layer"] = bool(r.get("abilities", False)) if kind == "floors" else None
            e["group"] = group_id(eval_name(d, rows_of(d)) or "unknown",
                                  split_fighter(r.get("low_level")), e["layer"],
                                  j.get("commit", ""))
        keep = ("seed", "outcome", "stage_reached", "rooms_entered", "hits_total",
                "half_hearts_lost", "wall_s", "boss")
        e["latest"] = [{k: r[k] for k in keep if k in r} for r in played(g)[:-LATEST - 1:-1]]
        runner = runners.get(j.get("game") or 1, {})
        if j["status"] == "running" and runner.get("alive") and runner.get("state") == "playing" \
                and runner.get("job") == j["id"]:
            e["now"] = _now(runner.get("status") or "", dirs[-1],
                            find_session(dirs[-1], store.root / "data" / "eval"))
        out[j["id"]] = e
    return out


# --------------------------------------------------------------------------- comparing

def _notes(a: dict, b: dict) -> list[str]:
    out = []
    if a["layer"] != b["layer"] and a["fighter"] != b["fighter"]:
        out.append("The fighter and the strategy layer both differ, so this can't say which of "
                   "the two made the difference.")
    elif a["kind"] == "floors" and a["fighter"] != b["fighter"]:
        out.append("This goes by stage reached, which shows only large differences. The queue "
                   "judges fighters by the health they lose in fights: see the health budget.")
    if a["commit"].split("+")[0] != b["commit"].split("+")[0]:
        names = [f"`{x['commit']}`" if x["commit"] else "a version that wasn't recorded"
                 for x in (a, b)]
        out.append(f"Played on different code ({names[0]} and {names[1]}): changes to the bot in "
                   "between can be part of the difference.")
    return out


def _unpaired_stage(a: dict, b: dict) -> V.Verdict:
    xa, xb = ([float(r["stage_reached"]) for r in played(g)] for g in (a, b))
    if not xa or not xb:
        raise ValueError("one side has no finished run")
    rng = np.random.default_rng(0)
    boot = [np.array(x)[rng.integers(0, len(x), (paired.N_RESAMPLE, len(x)))].mean(1)
            for x in (xa, xb)]
    lo, hi = np.percentile(boot[1] - boot[0], [2.5, 97.5])
    ma, mb = float(np.mean(xa)), float(np.mean(xb))
    d = paired.Diff(ma, mb, mb - ma, float(lo), float(hi), perm_p(xa, xb), 0, 0)
    return V._decide([V._row("stage", "stage reached", 1, 2, d, "all")], V.ALPHA,
                     f"{len(xa)} runs against {len(xb)}, on different seeds")


def _seed(r: dict) -> str:
    return str(r["seed"]).replace(" ", "").upper()


def _floors(a: dict, b: dict) -> tuple[V.Verdict, list[dict], list[dict]]:
    ra, rb = ({_seed(r): r for r in played(g)} for g in (a, b))
    pairs = [{"seed": ra[s]["seed"], "a": ra[s]["stage_reached"], "b": rb[s]["stage_reached"]}
             for s in ra if s in rb]
    if len(pairs) >= MIN_PAIRS:
        base, cand = ([float(p[k]) for p in pairs] for k in "ab")
        v = V._decide([V._row("stage", "stage reached", 1, 2, paired.compare(base, cand), "all")],
                      V.ALPHA, f"{len(pairs)} seeds both played, each compared with itself")
    else:
        v, pairs = _unpaired_stage(a, b), []
    sa, sb = ([r["stage_reached"] for r in played(g)] for g in (a, b))
    reach = []
    for s in REACH:
        ka, kb = sum(x >= s for x in sa), sum(x >= s for x in sb)
        if ka or kb:
            reach.append({"stage": s, "a": ka, "na": len(sa), "b": kb, "nb": len(sb),
                          "p": fisher_p(ka, len(sa), kb, len(sb))})
    return v, pairs, reach


def _rooms(a: dict, b: dict) -> list[dict]:
    """Rooms both played, the biggest change in hits first."""
    sides = [paired.rooms_of([(g["eval"], played(g))]) for g in (a, b)]
    out = []
    for k in sides[0]:
        if k in sides[1]:
            x, y = sides[0][k], sides[1][k]
            row = {"id": k[1], "goto": k[2], "boss": x.boss,
                   "a": _mean(x.hits), "b": _mean(y.hits),
                   "ca": f"{sum(x.clears)}/{len(x.clears)}",
                   "cb": f"{sum(y.clears)}/{len(y.clears)}"}
            if row["a"] != row["b"] or row["ca"] != row["cb"]:
                out.append(row)
    return sorted(out, key=lambda r: -abs(r["b"] - r["a"]))


def compare(a_id: str, b_id: str, store: evalq.Store) -> dict:
    """`b` against `a`. Raises ValueError when the two can't be compared."""
    a, b = get(a_id, store), get(b_id, store)
    if a["eval"] != b["eval"]:
        raise ValueError(f"one side played {a['eval']}, the other {b['eval']}: pick two of the "
                         "same eval")
    jobs = _open_jobs(store)
    out = {"kind": a["kind"], "eval": a["eval"], "a": _entry(a, jobs), "b": _entry(b, jobs),
           "notes": _notes(a, b), "pairs": [], "reach": [], "rooms": []}
    try:
        if a["kind"] == "floors":
            v, out["pairs"], out["reach"] = _floors(a, b)
        elif a["kind"] == "gauntlet":
            v = V.judge_gauntlet(a["dirs"], b["dirs"])
        else:
            v = V.judge_rooms(a["dirs"], b["dirs"])
            out["rooms"] = _rooms(a, b)
    except SystemExit as e:                      # the CLIs' way to refuse
        raise ValueError(str(e)) from None
    for side in (out["a"], out["b"]):
        if side["job"]:
            out["notes"].append(
                f"{side['fighter']} is still playing ({side['job']['done']} of "
                f"{side['job']['units']}): this is a look in between. The queue's own verdict, "
                "with stricter limits for early looks, is the one that counts.")
    out["verdict"] = {**v.to_json(), "lines": [
        {**x, "call": V.direction(x)} for x in v.lines]}
    return out


# --------------------------------------------------------------------------- why

def _side(runs: list) -> dict:
    """Where the health went in full runs (eval/run_report.py has the areas)."""
    from eval import run_report as RR
    hits = [h for r in runs for h in r.hits]
    rooms = sum(len(r.visits) for r in runs) or 1
    ends = Counter(h.area for r in runs if (h := RR.last_hit(r)))
    areas = {k: {"lost": sum(h.amount for h in hits if h.area == k), "deaths": ends[k],
                 "per_10": 10 * sum(h.amount for h in hits if h.area == k) / rooms,
                 "sources": [[s, n] for s, n in
                             Counter(h.source for h in hits if h.area == k).most_common(4)]}
             for k in RR.AREAS}
    stages = []
    for s in range(1, max((r.stage for r in runs), default=0) + 1):
        first, fights, bosses, won = [], 0, 0, 0
        for r in runs:
            here = [v for v in r.visits if v.stage == s]
            first += [here[0].hp_in] if here else []
            fights += sum(RR._is_fight(v) for v in here)
            fought = [f for f in boss_fights(r.visits) if f.stage == s]
            bosses += len(fought)
            won += sum(f.won for f in fought)
        lost = sum(h.amount for r in runs for h in r.hits if h.stage == s
                   and h.area != "cleared" and RR._is_fight(r.visits[h.visit]))
        stages.append({"stage": s, "got": sum(r.stage >= s for r in runs),
                       "died": sum(r.stage == s and r.outcome == "death" for r in runs),
                       "stuck": sum(r.stage == s and r.outcome in ("stuck", "timeout")
                                    for r in runs),
                       "hp": _mean(first), "per_fight": lost / fights if fights else None,
                       "bosses": bosses, "won": won})
    return {"runs": len(runs), "rooms": rooms, "areas": areas, "stages": stages}


def _runs(g: dict) -> list:
    """The logged runs of this group only: arms and earlier code share folders and sessions."""
    from eval import run_report as RR
    want = Counter(_seed(r) for *_, r in g["rows"])
    out = []
    for r in RR.load_group(g["dirs"]).runs:
        s = r.seed.replace(" ", "").upper()
        if want[s] and r.outcome not in V.NOT_PLAYED:
            want[s] -= 1
            out.append(r)
    return out


def logs(gids: list[str], store: evalq.Store) -> float:
    """What `why` would have to read: MB of logs not read since they last changed."""
    from eval import run_report as RR
    mb = 0.0
    for gid in gids:
        for d in get(gid, store)["dirs"]:
            s = find_session(d, catalog.ROOT / "data" / "eval")
            raw = s / "raw.jsonl.gz" if s else None
            if raw is None or not raw.exists():
                continue
            st, cache = raw.stat(), s / RR.CACHE
            try:                             # its stamp is the first thing in the file
                with open(cache, encoding="utf-8") as f:
                    head = f.read(200)
                known = json.loads(re.search(r'"stamp": (\[.*?\])', head).group(1))
            except (OSError, AttributeError, ValueError):
                known = None
            if known != [st.st_size, st.st_mtime, RR.VERSION]:
                mb += st.st_size / 1e6
    return round(mb, 1)


def why(a_id: str, b_id: str | None, store: evalq.Store) -> dict:
    from eval import budget
    from eval import run_report as RR
    a = get(a_id, store)
    b = get(b_id, store) if b_id else None
    if a["kind"] != "floors" or (b and b["kind"] != "floors"):
        raise ValueError("only full runs have this")
    try:
        ra = _runs(a)
        rb = _runs(b) if b else None
    except SystemExit as e:
        raise ValueError(str(e)) from None
    if not ra or (b and not rb):
        raise ValueError("no logged runs on one side")
    res = budget.compare(ra, rb) if b else budget.measure(ra)
    lines = [{**r, "call": V.direction(r)} for r in res.to_json()["rows"]]
    measures = []
    for m in RR.MEASURES:
        va = RR._values(m, ra)
        row = {"name": m.name, "task": m.task, "a": RR._fmt(m, RR.ratio(*va))}
        if b:
            vb = RR._values(m, rb)
            row |= {"b": RR._fmt(m, RR.ratio(*vb)), "p": RR.ratio_perm_p(va, vb)}
        measures.append(row)
    return {"pairs": res.pairs, "lines": lines, "measures": measures,
            "areas": [{"key": k, "text": RR.AREA_TEXT[k].replace("`", ""),
                       "owner": "controller" if k in RR.CONTROLLER else "fighter"}
                      for k in RR.AREAS],
            "a": _side(ra), "b": _side(rb) if b else None}


# --------------------------------------------------------------------------- checks

def _sim(fighter: str) -> dict:
    """The latest saved sim evals of a fighter: single rooms, and rooms in a row."""
    out = {}
    root = catalog.ROOT / "eval" / "sim_evals"
    for key, folder in (("rooms", root), ("sequences", root / "sequences")):
        for f in sorted(folder.glob("2*.json"), reverse=True):
            d = catalog._json(f) or {}
            p = next((p for p in d.get("policies", []) if p.get("name") == fighter), None)
            if p:
                out[key] = {**p, "when": _when(f), "commit": d.get("git", {}).get("commit", ""),
                            "file": catalog.rel(f)}
                break
    return out


def checks(fighter: str, store: evalq.Store) -> dict:
    """Every standard eval with what this fighter has of it, its sim evals, and the analyses
    that fit its results."""
    options = [o for o in OPTIONS if o in fighter]
    run = fighter
    for o in options:
        run = run.replace(o, "")
    d = catalog.ROOT / "runs" / run
    policy = next((catalog.rel(d / f) for f in ("best.npz", "policy.npz") if (d / f).exists()),
                  None)
    mine = [g for g in groups(store) if g["fighter"] == fighter]
    jobs = [j for j in store.jobs() if j["name"] == fighter and j["status"] in evalq.OPEN]
    steps = []
    for p in store.conf["protocol"].values():
        if p["measure"] in ("sim", "trial") or p.get("same_as"):
            continue                                 # steps of the queue, not evals of a fighter
        layer = None if p["runner"] == "rooms" else bool(p.get("abilities", True))
        done = []
        for g in mine:
            if g["eval"] == p["suite"] and g["layer"] == layer and g["n"]:
                done.append({**{k: g[k] for k in ("id", "n", "unit", "main", "commit", "last")},
                             "current": _current(store, p, g["commit"])})
        steps.append({**{k: p[k] for k in ("id", "title", "question", "units", "unit",
                                           "minutes")},
                      "done": done, "jobs": [{k: j[k] for k in ("id", "status", "done", "units")}
                                             for j in jobs if j["protocol"] == p["id"]]})
    return {"fighter": fighter, "policy": policy, "options": [o[1:] for o in options],
            "protocols": steps, "sim": _sim(fighter), "groups": mine}


def _current(store: evalq.Store, protocol: dict, commit: str) -> bool:
    """Whether results of this code compare with what would be played today."""
    if not protocol.get("since"):
        return True
    commit = re.split(r"[^0-9a-f]", commit)[0]
    if not commit:
        return False
    try:
        now = store.release_for(protocol, evalq.git("rev-parse", "HEAD", cwd=store.root))
        return store.era(protocol["id"], commit) == store.era(protocol["id"], now)
    except (OSError, evalq.subprocess.SubprocessError):
        return False


def analyses(kind: str) -> list[dict]:
    """Commands that take the results or the log of such an eval (`Command.about`)."""
    return [{"id": c.id, "title": c.title, "desc": c.desc, "about": c.about}
            for c in COMMANDS if c.about and kind in c.about["kinds"]]
