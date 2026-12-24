"""Which room suite a results dir was played on.

Challenge ids (r001...) repeat across suites, so results carry the suite's name and
a fingerprint of its challenges (`suite`, `suite_fp` in each results.jsonl row,
since 2026-12-20). Older rows have neither: `suite_of` recognizes them by matching
(challenge id, goto, seed) against the suites in eval/suites/.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from functools import lru_cache
from pathlib import Path

SUITES = Path(__file__).parent / "suites"
FP_FIELDS = ("id", "boss", "stage", "stage_type", "seed", "goto", "variant", "items")


def fingerprint(challenges: list[dict]) -> str:
    """Short hash of what defines the challenges (not their order of play)."""
    rows = sorted(json.dumps({k: c.get(k) for k in FP_FIELDS}, sort_keys=True)
                  for c in challenges)
    return hashlib.sha1("\n".join(rows).encode()).hexdigest()[:10]


@lru_cache(maxsize=1)
def known_suites(root: str = str(SUITES)) -> dict[str, tuple[str, frozenset]]:
    """name -> (fingerprint, {(id, goto, seed)}) for every room suite in eval/suites."""
    out = {}
    for p in sorted(Path(root).glob("*.toml")):
        with open(p, "rb") as f:
            s = tomllib.load(f)
        if s.get("kind") != "rooms":
            continue
        cs = s.get("challenge", [])
        out[s.get("name", p.stem)] = (fingerprint(cs),
                                      frozenset((c["id"], c["goto"], c["seed"]) for c in cs))
    return out


def suite_of(rows: list[dict]) -> str | None:
    """The suite name of room-eval rows (None for floor-eval rows). Rows that name a
    suite keep it; older ones are matched against eval/suites; "unknown" otherwise."""
    rows = [r for r in rows if "challenge" in r]
    if not rows:
        return None
    named = {r["suite"] for r in rows if r.get("suite")}
    if len(named) == 1 and all(r.get("suite") for r in rows):
        return named.pop()
    keys = {(r["challenge"], r.get("goto"), r.get("run_seed")) for r in rows}
    hits = [name for name, (_, ks) in known_suites().items() if keys <= ks]
    return hits[0] if len(hits) == 1 else "unknown"


def with_abilities(results: list[dict]) -> bool | None:
    """Whether these full runs had the strategy layer (bombs, items, shops, special rooms).
    Results from before 2026-12-23 don't say: they never had it. None for a mix."""
    kinds = {bool(r.get("abilities", False)) for r in results}
    return None if len(kinds) > 1 else kinds == {True}
