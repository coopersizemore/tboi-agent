"""The default fighter and the releases of the bot: eval/fighters.toml and eval/releases.toml.

Both are read by people and written by the eval queue, which is why changes are made to the text:
comments and older entries stay as they are.

`resolve("default")` or `resolve("v25")` gives the policy file, so no command or document has to
name the current run.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

FILE = Path(__file__).parent / "fighters.toml"
RELEASES = Path(__file__).parent / "releases.toml"
ANCHOR = "v22"                   # always compared with, so that small lucky gains don't add up


def load(path: Path = FILE) -> dict:
    """{"default": id, "references": [ids], "fighter": {id: ...}}, the default first."""
    with open(path, "rb") as f:
        c = tomllib.load(f)
    every = {x["id"]: x for x in c.get("fighter", [])}
    first = [c["default"], *c.get("references", [])]
    if missing := [i for i in first if i not in every]:
        raise ValueError(f"no [[fighter]] {', '.join(missing)} in {path.name}")
    order = [*dict.fromkeys(first), *(i for i in every if i not in first)]
    return {"default": c["default"], "references": [i for i in first[1:] if i != c["default"]],
            "fighter": {i: every[i] for i in order}}


def releases(path: Path = RELEASES) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "rb") as f:
        return tomllib.load(f).get("release", [])


def resolve(policy: str, path: Path = FILE) -> str:
    """The policy file of "default" or of a fighter's id; anything else comes back as it is."""
    if "/" in policy or "\\" in policy or policy.endswith(".npz"):
        return policy
    c = load(path)
    f = c["fighter"].get(c["default"] if policy == "default" else policy)
    return f["policy"] if f else policy


def options(name: str, path: Path = FILE) -> list[str]:
    """What the default or a named fighter plays with (beams, ...)."""
    if "/" in name or "\\" in name or name.endswith(".npz"):
        return []
    c = load(path)
    return c["fighter"].get(c["default"] if name == "default" else name, {}).get("options", [])


def new_id(policy: str, options: list[str], taken: dict[str, dict]) -> str:
    """`v29` for runs/ppo-v29-600m, `v28-beams` with an option; the run's name if it has no
    version, or if another run has it already."""
    run = Path(policy).parent.name
    m = re.search(r"(?:^|-)(v\d+[a-z]?)(?:-|$)", run)
    for name in ([m.group(1)] if m else []) + [run]:
        name = "-".join([name, *options])
        if name not in taken:
            return name
    raise ValueError(f"{name} is in {FILE.name} already")


def set_default(policy: str, options: list[str], why: str, path: Path = FILE) -> tuple[str, str]:
    """Makes this the default. The one before it and ANCHOR are what it is compared with from
    then on. Returns (new id, old id)."""
    c, text = load(path), path.read_text(encoding="utf-8")
    old = c["default"]
    new = next((i for i, f in c["fighter"].items()
                if (f["policy"], sorted(f.get("options", []))) == (policy, sorted(options))), None)
    if new == old:
        raise ValueError(f"{old} is the default already")
    if new is None:
        new = new_id(policy, sorted(options), c["fighter"])
        text = text.rstrip("\n") + (
            f"\n\n[[fighter]]\nid = {json.dumps(new)}\npolicy = {json.dumps(policy)}\n"
            + (f"options = {json.dumps(sorted(options))}\n" if options else "")
            + f"since = {json.dumps(why, ensure_ascii=False)}\n")
    refs = [i for i in dict.fromkeys([old, ANCHOR]) if i != new and i in c["fighter"]]
    for key, value in (("default", new), ("references", refs)):
        text, n = re.subn(rf"(?m)^{key} = [^#\n]*?(?=\s*(?:#|$))",
                          lambda _, k=key, v=value: f"{k} = {json.dumps(v)}", text, count=1)
        if n != 1:
            raise ValueError(f"no `{key} = ` line in {path.name}")
    tomllib.loads(text)
    path.write_text(text, encoding="utf-8", newline="\n")
    load(path)
    return new, old


def add_release(commit: str, date: str, mod: str, changes: int, path: Path = RELEASES) -> str:
    rid = f"r{len(releases(path)) + 1}"
    text = path.read_text(encoding="utf-8").rstrip("\n") if path.exists() else ""
    text += (f'\n\n[[release]]\nid = "{rid}"\ncommit = "{commit}"\ndate = {date}\n'
             f'mod = "{mod}"\nchanges = {changes}       # commits to the bot since then\n')
    path.write_text(text, encoding="utf-8", newline="\n")
    return rid
