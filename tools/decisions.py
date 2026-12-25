"""Read, re-judge and review the agent's strategic decisions (SPEC §10, TASKS S10).

    python -m tools.decisions data/eval/<ts>              # what was decided, how often, and why
    python -m tools.decisions data/eval/<ts> --check      # today's rules on the same menus:
                                                          # where would they choose differently?
    python -m tools.decisions data/eval/<ts> --review 100 # that many at random, without the
                                                          # choice, plus a key, for blind review
    python -m tools.decisions data/eval/<ts> --replay     # an older session without a decision
                                                          # log: run today's agent over it

Sessions keep decisions in `decisions.jsonl` (agent/strategy/options.py). With `--replay`
nothing the agent decides changes what happens next, since the log is fixed: good for
seeing which decisions come up, not for how they turn out. A mod before 0.4 is treated as
one that takes button presses.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from agent.controller import AgentController
from agent.strategy.options import Chooser, Decision
from agent.strategy.rules import ValueChooser
from bridge.logger import read_raw
from tools.names import folder


def read(session: Path) -> list[dict]:
    path = session / "decisions.jsonl"
    if not path.exists():
        raise SystemExit(f"{path} not found: an older session? Try --replay")
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            break                                    # cut off: the session is still open
    return out


class _NoFighter:
    """Stands still: the log says how the fights went."""

    name = "none"
    debug = type("D", (), {"goal": None, "target": None})()

    def act(self, world):
        return 0, 0

    def reset(self) -> None: ...

    def observe(self, obs) -> None: ...


def replay(session: Path, chooser: Chooser | None = None, runs: int = 0) -> Iterator[dict]:
    """The decisions today's agent makes when shown a logged session's observations."""
    agent, episode = AgentController("play", combat=_NoFighter(), chooser=chooser), 0
    for rec in read_raw(session):
        m = rec["msg"]
        if rec["dir"] != "in":
            continue
        if m.get("t") == "event":
            episode += m.get("name") == "game_started"
            if runs and episode > runs:
                return
            agent.on_event(m)
        elif m.get("t") == "obs":
            p = m["player"]
            p.setdefault("can_red", p.get("hearts", 0) < p.get("max_hearts", 0))
            p.setdefault("can_soul", True)
            agent.act(m, m["step"])
            for d in agent.decisions():
                yield {**d, "frame": m.get("frame"), "step": m["step"], "episode": episode}


def label(o: dict) -> str:
    what = o["args"].get("errand") or ("breach" if o["args"].get("breach") else "")
    return f"{o['skill']} ({what})" if what else o["skill"]


def summary(lines: list[dict]) -> str:
    made = [d for d in lines if d["t"] == "decision"]
    by_id = {(d.get("episode"), d["id"]): d for d in made}
    out = [f"{len(made)} decisions, {len({d.get('episode') for d in made})} runs"]
    for kind in sorted({d["kind"] for d in made}):
        some = [d for d in made if d["kind"] == kind]
        out.append(f"\n{kind}: {len(some)}, {sum(len(d['options']) for d in some) / len(some):.1f}"
                   " options on average")
        picks = Counter((label(d["options"][d["choice"]]), d["reason"]) for d in some)
        out += [f"  {n:6d}  {what}: {why}" for (what, why), n in picks.most_common()]
    results = Counter()
    for r in lines:
        d = by_id.get((r.get("episode"), r["id"])) if r["t"] == "outcome" else None
        if d is not None:
            results[(label(d["options"][d["choice"]]), r["event"])] += 1
    if results:
        out.append("\noutcomes reported")
        out += [f"  {n:6d}  {what} -> {event}" for (what, event), n in results.most_common()]
    return "\n".join(out)


def disagreements(lines: list[dict], chooser: Chooser) -> list[tuple[dict, int, str]]:
    """Logged decisions `chooser` would make differently: (line, its choice, its reason)."""
    out = []
    for d in lines:
        if d["t"] == "decision":
            i, why = chooser.choose(Decision.from_json(d))
            if i != d["choice"]:
                out.append((d, i, why))
    return out


def review(lines: list[dict], n: int, seed: int = 0) -> tuple[str, str]:
    """(menus without the choice, the choices): `n` decisions that offered one."""
    made = [d for d in lines if d["t"] == "decision"]
    some = random.Random(seed).sample(made, min(n, len(made)))
    menus, key = ["# Decisions to review\n"], ["# What was chosen\n"]
    for k, d in enumerate(some, 1):
        state = ", ".join(f"{a}={json.dumps(b)}" for a, b in d["state"].items())
        menus.append(f"## {k}. {d['kind']}\n\n{state}\n")
        for i, o in enumerate(d["options"]):
            extra = {a: o[a] for a in ("cost", "gain") if a in o}
            menus.append(f"{i}. {o['skill']} {json.dumps({**o['args'], **extra})}")
        menus.append("")
        key.append(f"{k}. option {d['choice']}: {d['reason']} "
                   f"(run {d.get('episode')}, step {d.get('step')})")
    return "\n".join(menus), "\n".join(key) + "\n"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("session", type=folder)
    p.add_argument("--check", action="store_true", help="compare with today's rules")
    p.add_argument("--review", type=int, default=0, metavar="N",
                   help="write N random decisions to review.md and the choices to review_key.md")
    p.add_argument("--replay", action="store_true", help="run today's agent over the raw log")
    p.add_argument("--runs", type=int, default=0, help="with --replay: stop after N game starts")
    p.add_argument("--out", type=Path, default=None,
                   help="where --review writes (default: the session folder)")
    args = p.parse_args(argv)
    lines = list(replay(args.session, runs=args.runs)) if args.replay else read(args.session)
    print(summary(lines))
    if args.check:
        found = disagreements(lines, ValueChooser())
        print(f"\ntoday's rules differ on {len(found)}")
        for d, i, why in found[:20]:
            print(f"  run {d.get('episode')} step {d.get('step')} {d['kind']}: "
                  f"{label(d['options'][d['choice']])} ({d['reason']}) -> "
                  f"{label(d['options'][i])} ({why})")
    if args.review:
        out = args.out or args.session
        out.mkdir(parents=True, exist_ok=True)
        for name, text in zip(("review.md", "review_key.md"), review(lines, args.review),
                              strict=True):
            (out / name).write_text(text, encoding="utf-8")
            print(f"wrote {out / name}")


if __name__ == "__main__":
    main()
