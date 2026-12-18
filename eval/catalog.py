"""Room and item catalog for the room eval, harvested from the real game.

    python -m eval.catalog --runs 30        # game running, mod connected (~3 min)
    -> eval/catalog/catalog.json            (appends to what is already there)

The game's room and item data are packed (the bundled ResourceExtractor crashes
on the current archives), and vanilla Lua can't list room configs. So the
catalog is taken from floors the game actually generates: for each run,
`restart 0`, then `stage 1`, `stage 3`, `stage 5` (Basement, Caves, Depths:
depth 1-3, StageType 0 since `stage N` without a letter forces it), and after
each the mod dumps every room on the floor (RoomConfig type, variant, shape,
stage file, spawn entity types). Every room seen this way can be loaded again
with `goto` on the same stage. The item config table is dumped once.

Also exported: the pools the suite generator (eval/room_suite.py) draws from.
"""

from __future__ import annotations

import argparse
import json
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from bridge import schema as S
from bridge.server import Controller, serve

CATALOG = Path(__file__).parent / "catalog" / "catalog.json"
ITEMS_TOML = Path(__file__).resolve().parents[1] / "agent" / "config" / "items.toml"

# Depth (1 Basement, 2 Caves, 3 Depths) -> the LevelStage the rooms come from.
DEPTH_STAGE = {1: 1, 2: 3, 3: 5}

ROOM_DEFAULT, ROOM_BOSS = 1, 5                    # RoomType
ITEM_PASSIVE, ITEM_ACTIVE, ITEM_FAMILIAR = 1, 3, 4  # ItemType
# Entity types that sit in rooms but aren't enemies to clear: SHOPKEEPER 17,
# FIREPLACE 33, MOVABLE_TNT 292.
NOT_ENEMIES = {17, 33, 292}

# Items that break a one-room challenge, whoever plays (CollectibleType values
# from enums.lua). Quest items are dropped by their TAG_QUEST flag as well.
CHALLENGE_EXCLUDE = {
    44: "TELEPORT: leaves the room",
    84: "WE_NEED_TO_GO_DEEPER: leaves the floor",
    127: "FORGET_ME_NOW: rerolls the floor",
    324: "UNDEFINED: leaves the room",
    419: "TELEPORT_2: leaves the room",
    422: "GLOWING_HOUR_GLASS: rewinds to the previous room",
    475: "PLAN_C: kills the player",
    482: "CLICKER: changes the character",
    550: "BROKEN_SHOVEL_1: Mom's foot hunts the player",
    577: "DAMOCLES: can end the run",
    580: "RED_KEY: opens new rooms",
    622: "GENESIS: leaves the run",
    628: "DEATH_CERTIFICATE: leaves the floor",
    636: "R_KEY: restarts the run",
    656: "DAMOCLES_PASSIVE: can end the run",
    703: "ESAU_JR: changes the character",
    721: "TMTRAINER: glitched items",
    238: "KEY_PIECE_1: quest", 239: "KEY_PIECE_2: quest",
    327: "POLAROID: quest", 328: "NEGATIVE: quest",
    626: "KNIFE_PIECE_1: quest", 627: "KNIFE_PIECE_2: quest",
    633: "DOGMA: quest", 668: "DADS_NOTE: quest",
}


# --------------------------------------------------------------------------- data

@dataclass(frozen=True)
class RoomEntry:
    depth: int
    stage: int
    type: int
    variant: int
    subtype: int
    shape: int
    stage_id: int
    name: str
    enemies: int          # spawn points holding an enemy type

    @property
    def boss(self) -> bool:
        return self.type == ROOM_BOSS

    @property
    def goto(self) -> str:
        """The `goto` target: d. = normal rooms of the current stage's file,
        s. = the special rooms file, x. = special rooms packed in the stage file."""
        if self.type == ROOM_DEFAULT:
            return f"d.{self.variant}"
        prefix = "s" if self.stage_id == 0 else "x"
        return f"{prefix}.boss.{self.variant}"


@dataclass
class Catalog:
    items: list[dict] = field(default_factory=list)
    levels: list[dict] = field(default_factory=list)
    mod_version: str | None = None

    @classmethod
    def load(cls, path: Path | str = CATALOG) -> Catalog:
        path = Path(path)
        if not path.exists():
            return cls()
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(d.get("items", []), d.get("levels", []), d.get("mod_version"))

    def save(self, path: Path | str = CATALOG) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        d = {"mod_version": self.mod_version, "items": self.items, "levels": self.levels}
        path.write_text(json.dumps(d, indent=None, separators=(",", ":")) + "\n", encoding="utf-8")

    def add_level(self, level: dict) -> bool:
        """Add one floor dump; False if this (seed, stage) is already in."""
        key = (level.get("seed"), level.get("stage"), level.get("stage_type"))
        if any((x.get("seed"), x.get("stage"), x.get("stage_type")) == key for x in self.levels):
            return False
        self.levels.append(level)
        return True

    # ------------------------------------------------------------------ pools

    def _levels(self, depth: int) -> list[dict]:
        stage = DEPTH_STAGE[depth]
        return [lv for lv in self.levels
                if lv.get("stage") == stage and lv.get("stage_type") == 0 and lv.get("rooms")]

    def rooms(self, depth: int, boss: bool) -> list[RoomEntry]:
        """Distinct rooms seen on this depth's floors: normal rooms with at least
        one enemy spawn, or boss rooms. Sorted, so draws are reproducible."""
        out: dict[tuple, RoomEntry] = {}
        for lv in self._levels(depth):
            for r in lv["rooms"]:
                rtype = int(r.get("type", 0))
                if rtype != (ROOM_BOSS if boss else ROOM_DEFAULT):
                    continue
                ents = r.get("ents") or []
                enemies = sum(1 for t in ents if 10 <= int(t) < 1000 and int(t) not in NOT_ENEMIES)
                if not boss and enemies == 0:
                    continue
                e = RoomEntry(depth, lv["stage"], rtype, int(r["variant"]),
                              int(r.get("subtype", 0)), int(r.get("shape", 1)),
                              int(r.get("stage_id", -1)), str(r.get("name", "")), enemies)
                out[(e.stage_id, e.type, e.variant)] = e
        return [out[k] for k in sorted(out)]

    def seeds(self, depth: int) -> list[str]:
        """Seeds whose floor at this depth had no curse (sorted)."""
        return sorted({lv["seed"] for lv in self._levels(depth)
                       if lv.get("seed") and int(lv.get("curses", 0)) == 0})

    def item_pool(self, use_blocklist: bool = True) -> list[dict]:
        """Collectibles a challenge may grant: passive, familiar or active; not
        hidden, not quest, not in CHALLENGE_EXCLUDE, and (by default) not in the
        scripted agent's blocklist (charge weapons etc. it can't fire)."""
        blocked = set(CHALLENGE_EXCLUDE)
        if use_blocklist:
            blocked |= agent_blocklist()
        out = []
        for it in self.items:
            if int(it.get("type", 0)) not in (ITEM_PASSIVE, ITEM_ACTIVE, ITEM_FAMILIAR):
                continue
            if it.get("hidden") or it.get("quest") or int(it["id"]) in blocked:
                continue
            out.append(it)
        return sorted(out, key=lambda it: int(it["id"]))

    def summary(self) -> str:
        lines = [f"{len(self.items)} items, {len(self.levels)} floors"]
        for depth in DEPTH_STAGE:
            lines.append(f"  depth {depth}: {len(self._levels(depth))} floors, "
                         f"{len(self.rooms(depth, False))} normal rooms, "
                         f"{len(self.rooms(depth, True))} boss rooms, "
                         f"{len(self.seeds(depth))} curse-free seeds")
        if self.items:
            lines.append(f"  item pool: {len(self.item_pool())} "
                         f"({sum(int(i['type']) == ITEM_ACTIVE for i in self.item_pool())} active)")
        return "\n".join(lines)


def agent_blocklist(path: Path = ITEMS_TOML) -> set[int]:
    with open(path, "rb") as f:
        return {int(x) for x in tomllib.load(f).get("collectibles", {}).get("blocklist", [])}


# --------------------------------------------------------------------------- harvest

class CatalogController(Controller):
    """restart -> stage 1 -> dump -> stage 3 -> dump -> stage 5 -> dump, `runs` times."""

    HOTKEYS: dict[str, str] = {}
    STATE_STEPS = 600            # steps (40 s) in one state before starting over

    def __init__(self, catalog: Catalog, runs: int, path: Path = CATALOG):
        self.catalog = catalog
        self.runs = runs
        self.path = path
        self.done_runs = 0
        self.state = "init"      # init | restarting | staging | dumping | done
        self.stages = list(DEPTH_STAGE.values())
        self.stage_i = 0
        self.seed = ""
        self.commands: list[str | dict] = []
        self.need_items = not catalog.items
        self.items: dict[int, dict] = {}
        self.added = Counter()
        self.state_steps = 0

    def _set(self, state: str) -> None:
        self.state, self.state_steps = state, 0

    def act(self, msg: dict, step: int) -> tuple[int, int]:
        self.observe(msg)
        return 0, 0

    def observe(self, msg: dict) -> None:
        if self.state == "init":
            self._restart()
        elif self.state != "done":
            self.state_steps += 1
            if self.state_steps > self.STATE_STEPS:
                print(f"catalog: stuck in {self.state}; restarting")
                self._restart()

    def on_event(self, msg: dict) -> None:
        name = msg.get("name")
        if name == "game_started" and not msg.get("continued") and self.state == "restarting":
            self.seed = str(msg.get("seed", ""))
            if self.need_items:
                self.commands.append({"name": "catalog", "args": {"what": "items"}})
                self.need_items = False
            self.stage_i = 0
            self._stage()
        elif name == "new_level" and self.state == "staging":
            if int(msg.get("stage", 0)) == self.stages[self.stage_i]:
                self._set("dumping")
                self.commands.append({"name": "catalog", "args": {"what": "rooms"}})
        elif name == "catalog_rooms" and self.state == "dumping":
            self._on_rooms(msg)
        elif name == "catalog_items":
            self._on_items(msg)

    def _on_rooms(self, msg: dict) -> None:
        if "error" in msg:
            print(f"catalog: room dump failed: {msg['error']}")
        else:
            level = {k: msg.get(k) for k in ("seed", "stage", "stage_type", "curses")}
            level["rooms"] = msg.get("rooms") or []
            if self.catalog.add_level(level):
                self.added[level["stage"]] += 1
        self.stage_i += 1
        if self.stage_i < len(self.stages):
            self._stage()
            return
        self.done_runs += 1
        self.catalog.save(self.path)
        print(f"catalog: run {self.done_runs}/{self.runs} (seed {self.seed}) | "
              f"floors added {dict(self.added)}")
        if self.done_runs >= self.runs:
            self._finish()
        else:
            self._restart()

    def _on_items(self, msg: dict) -> None:
        if "error" in msg:
            print(f"catalog: item dump failed at {msg.get('first')}: {msg['error']}")
        for it in msg.get("items") or []:
            self.items[int(it["id"])] = it
        if msg.get("done"):
            self.catalog.items = [self.items[k] for k in sorted(self.items)]
            self.catalog.save(self.path)
            print(f"catalog: {len(self.items)} items")

    def _restart(self) -> None:
        self._set("restarting")
        self.commands.append("restart 0")

    def _stage(self) -> None:
        self._set("staging")
        self.commands.append(f"stage {self.stages[self.stage_i]}")

    def _finish(self) -> None:
        self._set("done")
        print(self.catalog.summary())
        print(f"saved {self.path}. Type `quit`.")

    def take_commands(self) -> list[str | dict]:
        out, self.commands = self.commands, []
        return out

    def status(self) -> str:
        if self.state == "done":
            return "CATALOG DONE: type `quit`"
        return f"catalog run {self.done_runs + 1}/{self.runs} {self.state}"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Harvest the room/item catalog from the game")
    p.add_argument("--runs", type=int, default=30, help="runs to harvest (3 floors each)")
    p.add_argument("--catalog", default=str(CATALOG))
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--show", action="store_true", help="print the catalog summary and exit")
    args = p.parse_args(argv)
    cat = Catalog.load(args.catalog)
    if args.show:
        print(cat.summary())
        return
    print(f"catalog: {cat.summary()}")
    args.mode, args.out, args.delay_ms, args.no_log = "control", "data/eval", 0.0, True
    serve(args, CatalogController(cat, args.runs, Path(args.catalog)))


if __name__ == "__main__":
    main()
