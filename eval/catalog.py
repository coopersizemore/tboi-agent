"""Room and item catalog for the room eval, harvested from the real game.

    python -m eval.catalog --runs 15        # game running, mod connected; every floor
    python -m eval.catalog --runs 30 --floors classic   # Basement/Caves/Depths only (~3 min)
    -> eval/catalog/catalog.json            (appends to what is already there)

The game's room and item data are packed (the bundled ResourceExtractor crashes
on the current archives), and vanilla Lua can't list room configs. So the
catalog is taken from floors the game actually generates: for each run,
`restart 0`, then `stage <n><letter>` for each floor in the list (`classic`:
1, 3, 5 = Basement, Caves, Depths; `full`: every floor of a normal run, alt
floors included, see FULL_FLOORS), and after each the mod dumps every room on
the floor (RoomConfig type, variant, shape, stage file, spawn entity types).
Every room seen this way can be loaded again with `goto` on the same floor
(stage and StageType). The item config table is dumped once.

Start it from an UNSEEDED run: `restart` keeps the seed of a seeded run (any eval
leaves one behind), so every harvest run would be the same floors. The harvest
stops when a seed repeats; exit to the menu, start a normal run, and run it again.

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
from bridge.games import CHOICES, game_port
from bridge.server import Controller, serve

CATALOG = Path(__file__).parent / "catalog" / "catalog.json"
ITEMS_TOML = Path(__file__).resolve().parents[1] / "agent" / "config" / "items.toml"

# Depth (1 Basement, 2 Caves, 3 Depths) -> the LevelStage the rooms come from.
DEPTH_STAGE = {1: 1, 2: 3, 3: 5}

# StageType (enums.lua: ORIGINAL 0, WOTL 1, AFTERBIRTH 2, REPENTANCE 4, REPENTANCE_B 5)
# -> the console's `stage` letter. `stage N` alone forces StageType 0.
STAGE_LETTER = {0: "", 1: "a", 2: "b", 4: "c", 5: "d"}
# A floor is (LevelStage, StageType). Chapters 1-3 (stages 1-6): the original floor, its
# two Rebirth alts and the two Repentance alts (e.g. Basement, Cellar, Burning Basement,
# Downpour, Dross). Womb (7-8): Womb, Utero, Scarred Womb, Corpse. Then Blue Womb (9),
# Sheol / Cathedral (10), Dark Room / Chest (11). Left out: the Void (12: its rooms come
# from other floors' files, so `goto d.N` there is not the catalogued room) and Home.
CLASSIC_FLOORS = [(1, 0), (3, 0), (5, 0)]
FULL_FLOORS = ([(s, t) for s in range(1, 7) for t in (0, 1, 2, 4, 5)]
               + [(s, t) for s in (7, 8) for t in (0, 1, 2, 4)]
               + [(9, 0), (10, 0), (10, 1), (11, 0), (11, 1)])


def stage_command(stage: int, stage_type: int = 0) -> str:
    return f"stage {int(stage)}{STAGE_LETTER[int(stage_type)]}"


def chapter(stage: int) -> int:
    """The run's chapter: 1-4 for stages 1-8 (two floors each), 5 for Blue Womb and
    Sheol/Cathedral (9-10), 6 for Dark Room/Chest (11)."""
    stage = int(stage)
    return (stage + 1) // 2 if stage <= 8 else (5 if stage <= 10 else 6)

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

    stage_type: int = 0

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

    def floors(self) -> list[tuple[int, int]]:
        """(stage, StageType) of every floor with a room dump, sorted."""
        return sorted({(int(lv["stage"]), int(lv.get("stage_type", 0)))
                       for lv in self.levels if lv.get("rooms")})

    def floor_rooms(self, stage: int, stage_type: int, boss: bool) -> list[RoomEntry]:
        """Like `rooms`, for one floor (stage, StageType); `depth` is its chapter."""
        out: dict[tuple, RoomEntry] = {}
        for lv in self.levels:
            if (int(lv["stage"]), int(lv.get("stage_type", 0))) != (stage, stage_type):
                continue
            for r in lv.get("rooms") or []:
                rtype = int(r.get("type", 0))
                if rtype != (ROOM_BOSS if boss else ROOM_DEFAULT):
                    continue
                ents = r.get("ents") or []
                enemies = sum(1 for t in ents if 10 <= int(t) < 1000 and int(t) not in NOT_ENEMIES)
                if not boss and enemies == 0:
                    continue
                e = RoomEntry(chapter(stage), stage, rtype, int(r["variant"]),
                              int(r.get("subtype", 0)), int(r.get("shape", 1)),
                              int(r.get("stage_id", -1)), str(r.get("name", "")), enemies,
                              stage_type)
                out[(e.stage_id, e.type, e.variant)] = e
        return [out[k] for k in sorted(out)]

    def floor_seeds(self, stage: int, stage_type: int) -> list[str]:
        """Seeds whose floor (stage, StageType) had no curse (sorted)."""
        return sorted({lv["seed"] for lv in self.levels
                       if (int(lv["stage"]), int(lv.get("stage_type", 0))) == (stage, stage_type)
                       and lv.get("rooms") and lv.get("seed") and int(lv.get("curses", 0)) == 0})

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
        extra = [f for f in self.floors() if f not in CLASSIC_FLOORS]
        if extra:
            normal = sum(len(self.floor_rooms(s, t, False)) for s, t in self.floors())
            boss = sum(len(self.floor_rooms(s, t, True)) for s, t in self.floors())
            lines.append(f"  all floors: {len(self.floors())} kinds ({len(extra)} beyond "
                         f"the classic 3), {normal} normal rooms, {boss} boss rooms")
        if self.items:
            lines.append(f"  item pool: {len(self.item_pool())} "
                         f"({sum(int(i['type']) == ITEM_ACTIVE for i in self.item_pool())} active)")
        return "\n".join(lines)


def agent_blocklist(path: Path = ITEMS_TOML) -> set[int]:
    with open(path, "rb") as f:
        return {int(x) for x in tomllib.load(f).get("collectibles", {}).get("blocklist", [])}


# --------------------------------------------------------------------------- harvest

class CatalogController(Controller):
    """restart -> for each floor: `stage <n><letter>` -> dump; `runs` times."""

    HOTKEYS: dict[str, str] = {}
    STATE_STEPS = 600            # steps (40 s) in one state before starting over

    def __init__(self, catalog: Catalog, runs: int, path: Path = CATALOG,
                 floors: list[tuple[int, int]] | None = None):
        self.catalog = catalog
        self.runs = runs
        self.path = path
        self.done_runs = 0
        self.state = "init"      # init | restarting | staging | dumping | done
        self.floors = list(floors or CLASSIC_FLOORS)
        self.stage_i = 0
        self.seed = ""
        self.commands: list[str | dict] = []
        self.need_items = not catalog.items
        self.items: dict[int, dict] = {}
        self.added = Counter()
        self.state_steps = 0
        self.seen_seeds: set[str] = set()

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
            if self.seed in self.seen_seeds:
                self._set("done")
                print(f"catalog: seed {self.seed} came back on restart: the game is on a seeded "
                      "run, so every run would repeat it. Exit to the main menu, start a normal "
                      "(unseeded) run, then start the harvest again. Type `quit`.")
                return
            self.seen_seeds.add(self.seed)
            if self.need_items:
                self.commands.append({"name": "catalog", "args": {"what": "items"}})
                self.need_items = False
            self.stage_i = 0
            self._stage()
        elif name == "new_level" and self.state == "staging":
            stage, stype = self.floors[self.stage_i]
            if int(msg.get("stage", 0)) == stage:
                got = int(msg.get("stage_type", stype))
                if got != stype:
                    print(f"catalog: `{stage_command(stage, stype)}` gave StageType {got}")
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
                self.added[f"{level['stage']}.{level['stage_type']}"] += 1
        self.stage_i += 1
        if self.stage_i < len(self.floors):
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
        self.commands.append(stage_command(*self.floors[self.stage_i]))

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
    p.add_argument("--runs", type=int, default=15, help="runs to harvest (each visits every floor)")
    p.add_argument("--floors", choices=("full", "classic"), default="full",
                   help="full: every floor of a run, alt floors included; classic: 1, 3, 5")
    p.add_argument("--catalog", default=str(CATALOG))
    p.add_argument("--port", type=int, default=S.DEFAULT_PORT)
    p.add_argument("--game", dest="port", type=game_port, default=argparse.SUPPRESS,
                   metavar=CHOICES, help="which open copy of the game (docs/several-games.md)")
    p.add_argument("--show", action="store_true", help="print the catalog summary and exit")
    args = p.parse_args(argv)
    cat = Catalog.load(args.catalog)
    if args.show:
        print(cat.summary())
        return
    print(f"catalog: {cat.summary()}")
    args.mode, args.out, args.delay_ms, args.no_log = "control", "data/eval", 0.0, True
    floors = FULL_FLOORS if args.floors == "full" else CLASSIC_FLOORS
    print(f"catalog: {len(floors)} floors per run")
    serve(args, CatalogController(cat, args.runs, Path(args.catalog), floors))


if __name__ == "__main__":
    main()
