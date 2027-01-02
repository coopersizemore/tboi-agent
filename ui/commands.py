"""The command registry: every CLI the dashboard can launch, in one place.

Each `Command` names the module it runs, its parameters (rendered as a form),
where it runs (Windows, WSL or PowerShell), whether it talks to the game (only
one of those at a time per open game: they listen on its bridge port), and quick stdin
lines for the commands that read the terminal. Adding a CLI to the project
means adding one entry here.

`build_argv` turns form values into the process argv, and `display` into the
exact command line the user would type, which the dashboard shows next to
every job.
"""

from __future__ import annotations

import os
import shlex
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bridge.games import PORTS

ROOT = Path(__file__).resolve().parent.parent
WSL_DISTRO = os.environ.get("TBOI_WSL_DISTRO", "Ubuntu")
WSL_PYTHON = os.environ.get("TBOI_WSL_PYTHON", "~/.venvs/tboi-agent/bin/python")


@dataclass
class Param:
    name: str                       # form key
    flag: str | None = None         # "--task"; None = positional
    kind: str = "str"               # str | int | float | choice | flag | multi | lines
    default: object = None
    choices: list[str] | None = None
    source: str | None = None       # dynamic choices: see catalog.options()
    help: str = ""
    required: bool = False
    repeat_flag: bool = False       # lines: one `--flag value` per line (train.bc --set)


@dataclass
class Command:
    id: str
    title: str
    group: str
    desc: str
    module: str | None = None       # python -m <module>
    argv: list[str] | None = None   # fixed argv instead of a module (PowerShell script)
    side: str = "win"               # win | wsl | shell
    params: list[Param] = field(default_factory=list)
    game: bool = False              # talks to the game over the bridge port
    quick: list[list[str]] = field(default_factory=list)   # [label, stdin line]
    stdin: bool = False             # reads terminal commands (show the input box)
    outputs: str = ""               # where results land, shown in the form
    # An analysis of an eval, offered on its page: {"kinds": floors | gauntlet | rooms, "param":
    # the form field, "takes": evals (results folders) | sessions (logs) | session (one log)}.
    about: dict | None = None

    def to_json(self) -> dict:
        return asdict(self)


POLICY = [
    Param("policy", "--policy", "str", None, source="policies",
          help="fight with a trained policy instead of the scripted combat bot"),
    Param("sample", "--sample", "flag", False,
          help="with a policy: sample actions instead of taking the most likely"),
    Param("beams", "--beams", "flag", False,
          help="with a policy: step off the line of a beam that is being charged"),
    Param("standoff", "--standoff", "flag", False,
          help="with a policy: step back before the last shot at an enemy that explodes"),
    Param("release", "--release", "flag", False,
          help="with a policy: charge Maw of the Void and the like, and let go when it pays"),
]
GAME = Param("game", "--game", "choice", "1", [str(n) for n in PORTS],
             help="which open copy of the game (docs/several-games.md)")
GAME_QUICK = [["mode record", "mode record"], ["mode control", "mode control"]]
TAKEOVER_QUICK = [["takeover on/off", "takeover"]]

COMMANDS: list[Command] = [
    # ---------------------------------------------------------------- game
    Command(
        "bridge", "Bridge server (record / pattern)", "Game",
        "You play and demos are logged, or a test pattern drives Isaac. F5 toggles "
        "record/control in game. Anything typed that isn't a bridge command runs as a "
        "game console command (e.g. goto s.boss.1010).",
        module="bridge.server", game=True, stdin=True,
        params=[
            Param("mode", "--mode", "choice", "record", ["record", "control"]),
            Param("pattern", "--pattern", "choice", "square",
                  ["still", "square", "spin", "random"]),
            Param("no_log", "--no-log", "flag", False, help="don't write a session"),
            GAME,
        ],
        quick=GAME_QUICK + [["pattern square", "pattern square"],
                            ["pattern random", "pattern random"]],
        outputs="data/demos/<timestamp>/"),
    Command(
        "agent", "Scripted agent", "Game",
        "The agent plays in the real game. F5 mode, F6 walk, F7 fight, F8 play.",
        module="agent.run", game=True, stdin=True,
        params=[
            Param("task", "--task", "choice", "play", ["walk", "fight", "play"]),
            Param("mode", "--mode", "choice", "control", ["record", "control"]),
            *POLICY,
            Param("takeover", "--takeover", "flag", False,
                  help="DAgger: any move/shoot key you press overrides the agent "
                       "(logged as corrections to data/takeover)"),
            Param("seed", "--seed", "int", 0),
            Param("no_abilities", "--no-abilities", "flag", False,
                  help="play as before mod 0.4: no bombs, actives, cards, pills or errands"),
            Param("weigh_explore", "--weigh-explore", "flag", False,
                  help="see the rest of a floor only while a room is worth its health"),
            Param("no_log", "--no-log", "flag", False),
            GAME,
        ],
        quick=[["task walk", "task walk"], ["task fight", "task fight"],
               ["task play", "task play"]] + GAME_QUICK + TAKEOVER_QUICK,
        outputs="data/agent/<timestamp>/ (data/takeover/ with takeover)"),
    Command(
        "rooms", "Room eval", "Game",
        "One room per challenge (every 5th a boss). Bot by default; tick 'human' to play "
        "it yourself and log BC demos. In game: F8 skips a challenge, F7 retries (human).",
        module="eval.run_rooms", game=True, stdin=True,
        params=[
            Param("suite", "--suite", "str", "eval/suites/rooms.toml", source="suites"),
            Param("human", "--human", "flag", False, help="you play (logged to data/demos)"),
            Param("takeover", "--takeover", "flag", False,
                  help="the bot plays, your keys override it; corrections logged to "
                       "data/takeover (train suites only)"),
            Param("only", "--only", "int", 0, help="play only the first N challenges (0 = all)"),
            Param("start", "--start", "int", 1, help="start at challenge N (1-based)"),
            Param("repeat", "--repeat", "int", 1,
                  help="play the suite N times back to back, each run into its own results "
                       "dir (3 = a full measurement)"),
            *POLICY,
            Param("no_log", "--no-log", "flag", False),
            GAME,
        ],
        quick=GAME_QUICK + TAKEOVER_QUICK,
        outputs="eval/results/<timestamp>[-run]/ and data/eval/<timestamp>/ "
                "(data/demos with human, data/takeover with takeover)"),
    Command(
        "floors", "Floor eval", "Game",
        "Restart, seed and play each suite seed. Set 'harvest' once to fill the suite "
        "with new seeds. F8 skips a seed.",
        module="eval.run_eval", game=True, stdin=True,
        params=[
            Param("suite", "--suite", "str", "eval/suites/basement.toml", source="suites"),
            Param("seeds", "--seeds", "int", 0, help="only the first N seeds (0 = all)"),
            Param("seeds_from", "--seeds-from", "multi", [], source="evals",
                  help="play the seeds of these earlier evals"),
            Param("arm", "--arm", "lines", "", repeat_flag=True,
                  help="instead of a policy: one NAME=POLICY[+beams] per line. Each plays every "
                       "seed"),
            Param("harvest", "--harvest", "int", 0, help="harvest N seeds into the suite"),
            *POLICY,
            Param("no_abilities", "--no-abilities", "flag", False,
                  help="play as before mod 0.4: no bombs, actives, cards, pills or errands"),
            Param("weigh_explore", "--weigh-explore", "flag", False,
                  help="see the rest of a floor only while a room is worth its health"),
            Param("no_log", "--no-log", "flag", False),
            GAME,
        ],
        quick=GAME_QUICK,
        outputs="eval/results/<timestamp>[-run]/ and data/eval/<timestamp>/"),
    Command(
        "catalog", "Harvest room/item catalog", "Game",
        "Plays runs in the game to harvest rooms and items into the catalog the room "
        "suites are generated from. 'show' prints the current catalog without the game.",
        module="eval.catalog", game=True, stdin=True,
        params=[
            Param("runs", "--runs", "int", 15, help="runs to harvest (every floor each)"),
            Param("floors", "--floors", "choice", "full", ["full", "classic"],
                  help="full: every floor of a run; classic: Basement/Caves/Depths"),
            Param("show", "--show", "flag", False, help="print the summary and exit"),
            GAME,
        ],
        outputs="eval/catalog/catalog.json"),

    Command("launch_game", "Open the game", "Game",
            "Opens game 1, or the first of games 2 to 4 that isn't open. The output says which "
            "save slot to choose in it; then start a run.", side="shell",
            argv=["powershell", "-ExecutionPolicy", "Bypass", "-File",
                  "scripts/launch_game.ps1"],
            outputs="printed"),

    # ---------------------------------------------------------------- data
    Command(
        "room_suite", "Generate room suite", "Data",
        "Generate a room-eval suite from the catalog. Same rng = same suite. For demo "
        "suites use purpose=train and hold out the eval suite.",
        module="eval.room_suite",
        params=[
            Param("name", "--name", "str", "rooms"),
            Param("count", "--count", "int", 50),
            Param("rng", "--rng", "int", 0),
            Param("purpose", "--purpose", "choice", "eval", ["eval", "train"]),
            Param("boss_every", "--boss-every", "int", 5),
            Param("items_per_depth", "--items-per-depth", "int", 2),
            Param("floors", "--floors", "choice", "classic", ["classic", "full"],
                  help="full: every catalogued floor, spread over the run's chapters"),
            Param("holdout", "--holdout", "multi", [], source="suites",
                  help="suites whose rooms to leave out"),
            Param("allow_blocklisted", "--allow-blocklisted", "flag", False),
        ],
        outputs="eval/suites/<name>.toml"),
    Command(
        "reencode", "Re-encode a session", "Data",
        "Convert an old session to the current schema (writes <session>-v<N>; the "
        "original is untouched).",
        module="tools.reencode",
        params=[
            Param("session", None, "str", None, source="sessions", required=True),
            Param("force", "--force", "flag", False, help="overwrite an existing output"),
        ],
        outputs="data/<kind>/<timestamp>-v<N>/"),
    Command(
        "archive", "Archive stale artifacts", "Data",
        "Move what the code's schema can't use (runs, BC datasets, re-encoded session "
        "copies on another schema) into _archive/ folders, logged in MANIFEST.jsonl. "
        "Also runs after a full golden regen. Without apply: a dry run.",
        module="tools.archive",
        params=[Param("apply", "--apply", "flag", False, help="move them (else: list)")],
        outputs="runs/_archive/, data/<kind>/_archive/"),
    Command(
        "rename_data", "Name old data folders", "Data",
        "Add fighter and eval to the names of session and results folders from before they got "
        "them by themselves. Leaves alone what the eval queue still needs: run it again when the "
        "queue is done. Old names keep working. Without apply: a dry run.",
        module="tools.rename_data",
        params=[Param("apply", "--apply", "flag", False, help="rename them (else: list)"),
                Param("undo", "--undo", "flag", False, help="take every rename back")],
        outputs="data/RENAMES.jsonl"),
    Command(
        "replay_html", "Export replay HTML", "Data",
        "Write a standalone replay.html into the session folder (the Replay tab shows "
        "the same thing without a file).",
        module="tools.replay",
        params=[
            Param("session", None, "str", None, source="sessions", required=True),
            Param("start", "--start", "int", 0),
            Param("steps", "--steps", "int", 0, help="max steps (0 = all)"),
        ],
        outputs="<session>/replay.html"),
    # ---------------------------------------------------------------- analysis
    Command(
        "decisions", "Strategic decisions", "Analysis",
        "What the agent decided (route, pedestals, item use), how often and why. Older "
        "sessions have no decision log: tick 'replay' to run today's agent over them.",
        module="tools.decisions",
        about={"kinds": ["floors"], "param": "session", "takes": "session"},
        params=[
            Param("session", None, "str", None, source="sessions", required=True),
            Param("check", "--check", "flag", False,
                  help="where would today's rules choose differently?"),
            Param("review", "--review", "int", 0,
                  help="write N random decisions for blind review, plus a key"),
            Param("replay", "--replay", "flag", False),
            Param("runs", "--runs", "int", 0, help="with replay: stop after N game starts"),
        ],
        outputs="printed (review: <session>/review.md, review_key.md)"),
    Command(
        "danger", "Learn what enemies cost", "Analysis",
        "How well logged fights predict damage per enemy type. 'write' updates "
        "agent/config/danger.toml, which decides when a fight is tough enough for an item.",
        module="tools.danger",
        about={"kinds": ["floors", "gauntlet", "rooms"], "param": "sessions", "takes": "sessions"},
        params=[Param("sessions", None, "multi", [], source="sessions", required=True),
                Param("write", "--write", "flag", False)],
        outputs="printed (agent/config/danger.toml with write)"),
    Command(
        "secret_eval", "Score secret-room guesses", "Analysis",
        "How often the agent's guesses at secret rooms are right, on logged floors.",
        module="tools.secret_eval",
        about={"kinds": ["floors"], "param": "sessions", "takes": "sessions"},
        params=[Param("sessions", None, "multi", [], source="sessions", required=True)],
        outputs="printed"),
    Command(
        "charge_spike", "Measure charging items", "Game",
        "Gives him each item that charges, holds fire for different times and notes what comes "
        "out (tasks C11, T11). About a minute per item; needs mod 0.4.3.",
        module="tools.charge_spike", game=True, stdin=True, params=[GAME],
        outputs="data/spikes/<ts>-charge.md"),
    Command(
        "perf", "Game speed (perf)", "Analysis",
        "fps per minute, render frame times and mod Lua cost for sessions.",
        module="tools.perf",
        about={"kinds": ["floors", "gauntlet", "rooms"], "param": "sessions", "takes": "sessions"},
        params=[Param("sessions", None, "multi", [], source="sessions", required=True),
                Param("bucket", "--bucket", "float", 60.0, help="seconds per row")],
        outputs="printed"),
    Command(
        "aggregate", "Pool / compare evals", "Analysis",
        "Pool eval runs, and compare against another group: room suites room by room, "
        "floor evals with Fisher / permutation tests. Use 3 runs per side.",
        module="eval.aggregate",
        about={"kinds": ["floors", "rooms"], "param": "runs", "takes": "evals"},
        params=[
            Param("runs", None, "multi", [], source="evals", required=True),
            Param("vs", "--vs", "multi", [], source="evals"),
        ],
        outputs="printed (the Compare tab draws it)"),
    Command(
        "triage", "Failure triage", "Analysis",
        "Why the policy got hit: each bot hit bucketed as a missing/partial sim mechanic, "
        "low human demo coverage, or a policy problem; failed challenges listed. Finds "
        "the eval session from the results' timestamp.",
        module="eval.triage",
        about={"kinds": ["rooms", "gauntlet"], "param": "results", "takes": "evals"},
        params=[
            Param("results", None, "multi", [], source="evals", required=True),
            Param("demos", "--demos", "multi", ["data/demos", "data/takeover"],
                  source="demo_paths", help="human sessions for demo coverage"),
        ],
        outputs="<first results dir>/triage.md"),
    Command(
        "run_report", "Full-run report", "Analysis",
        "What hurt, killed and stalled the bot in floor and endless evals: damage by area "
        "(plate rooms, cleared rooms, approach, bosses, ...) and controller mode, bosses, stuck "
        "runs, and the numbers docs/TASKS.md judges fixes by. Pick later runs under vs to "
        "compare. Finds the eval session from the results' timestamp.",
        module="eval.run_report",
        about={"kinds": ["floors"], "param": "results", "takes": "evals"},
        params=[
            Param("results", None, "multi", [], source="evals", required=True),
            Param("vs", "--vs", "multi", [], source="evals", help="later runs to compare"),
        ],
        outputs="<first results dir, of vs if given>/run_report.md"),
    Command(
        "full_clear", "Cost of full clears", "Analysis",
        "Health lost, won back and items found in the rooms he still explored once he knew "
        "the boss room, the treasure room and the shop. Takes evals and played sessions.",
        module="eval.full_clear",
        about={"kinds": ["floors"], "param": "sources", "takes": "evals"},
        params=[Param("sources", None, "multi", [], source="evals", required=True)]),
    Command(
        "arrivals", "State on reaching a floor", "Analysis",
        "Health, coins, bombs, keys and items of full runs when they first got to a stage.",
        module="eval.arrivals",
        about={"kinds": ["floors"], "param": "results", "takes": "evals"},
        params=[
            Param("results", None, "multi", [], source="evals", required=True),
            Param("stage", "--stage", "int", 4),
        ]),
    Command(
        "fights", "What fights are made of", "Analysis",
        "Enemy toughness and speed, shots, warnings and causes of hits in logged fights, normal "
        "and boss rooms apart. The sim's side: Fights in the sim.",
        module="eval.fights",
        about={"kinds": ["floors", "gauntlet", "rooms"], "param": "sessions", "takes": "sessions"},
        params=[
            Param("sessions", None, "multi", [], source="sessions", required=True),
            Param("json", "--json", "str", None, help="also write the measures to this file"),
        ]),
    Command(
        "budget", "Health budget", "Analysis",
        "Full runs split by who is responsible: health lost in fights (fighter), outside them "
        "(controller), found (planner). With vs: what changed, pair by pair on shared seeds.",
        module="eval.budget",
        about={"kinds": ["floors"], "param": "results", "takes": "evals"},
        params=[
            Param("results", None, "multi", [], source="evals", required=True),
            Param("vs", "--vs", "multi", [], source="evals", help="later runs to compare"),
        ]),
    Command(
        "gauntlet", "Gauntlet score", "Analysis",
        "Runs of 8 rooms on one health bar: rooms cleared and health lost. Play it with Room "
        "eval on eval/suites/gauntlet.toml (tick 'human' to set the mark yourself).",
        module="eval.gauntlet",
        about={"kinds": ["gauntlet"], "param": "results", "takes": "evals"},
        params=[
            Param("results", None, "multi", [], source="evals", required=True),
            Param("vs", "--vs", "multi", [], source="evals", help="later evals to compare"),
        ]),
    Command(
        "power", "How much to play", "Analysis",
        "The smallest difference an eval of each size can show, and its cost. For sizing a new "
        "protocol in eval/protocols.toml.",
        module="eval.power",
        params=[
            Param("results", None, "multi", [], source="evals", required=True),
            Param("vs", "--vs", "multi", [], source="evals", required=True),
        ]),
    Command(
        "ledger", "Checkpoint ledger", "Analysis",
        "Every policy (parent, data, sim eval) and its pooled real-game results per "
        "challenge set, with the sim/real ranking from the latest train.sim_eval.",
        module="eval.ledger", params=[], outputs="eval/ledger.md"),

    # ---------------------------------------------------------------- training
    Command(
        "dataset", "Build BC dataset", "Training",
        "Human COMBAT/WAIT steps from demo sessions, split by room visit. Encodes from "
        "the raw logs, so no re-encode is needed first.",
        module="train.dataset",
        params=[
            Param("paths", None, "multi", ["data/demos"], source="demo_paths", required=True),
            Param("name", "--name", "str", None, required=True),
            Param("val_pct", "--val-pct", "float", 15.0),
            Param("allow_old", "--allow-old", "flag", False, help="include mod < 0.2 sessions"),
        ],
        outputs="data/bc/<name>/{train,val}.npz + summary.md"),
    Command(
        "bc", "Train BC (WSL2)", "Training",
        "Behavior cloning with JAX in WSL2. Overrides are SECTION.KEY=VALUE, one per line "
        "(e.g. train.lr=3e-4). Fine-tune an existing policy on takeover corrections: "
        "train.init=\"runs/<run>\", train.anchor_kl=0.1, train.correction_weight=3. "
        "Config: train/configs/bc.toml.",
        module="train.bc", side="wsl",
        params=[
            Param("data", "--data", "str", None, source="datasets", required=True),
            Param("name", "--name", "str", None, required=True),
            Param("config", "--config", "str", "train/configs/bc.toml"),
            Param("set", "--set", "lines", "", repeat_flag=True,
                  help="one SECTION.KEY=VALUE per line"),
        ],
        outputs="runs/<name>/{policy.npz, summary.md, metrics.jsonl}"),
    Command(
        "ppo", "Train PPO in the sim (WSL2)", "Training",
        "PPO on the JAX room simulator, on the GPU in WSL2. Overrides are SECTION.KEY=VALUE, "
        "one per line (e.g. ppo.total_steps=20000000, sim.n_enemies=[1,2], "
        "ppo.init=\"runs/m3-first-v6/policy.npz\" to start from BC). "
        "Config: train/configs/ppo.toml.",
        module="train.ppo", side="wsl",
        params=[
            Param("name", "--name", "str", None, required=True),
            Param("config", "--config", "str", "train/configs/ppo.toml"),
            Param("set", "--set", "lines", "", repeat_flag=True,
                  help="one SECTION.KEY=VALUE per line"),
        ],
        outputs="runs/<name>/{policy.npz, best.npz, summary.md, metrics.jsonl}"),
    Command(
        "sim_eval", "Evaluate policies in the sim (WSL2)", "Training",
        "Greedy play on the same fixed sim rooms for each policy: clear rate, hits per room, "
        "deaths. The sim half of the sim/real ranking check.",
        module="train.sim_eval", side="wsl",
        params=[
            Param("policies", None, "str", None, required=True,
                  help="run dirs or .npz files, space-separated"),
            Param("rooms", "--rooms", "int", 1024),
            Param("set", "--set", "lines", "", repeat_flag=True,
                  help="one sim.KEY=VALUE per line"),
            Param("sequence", "--sequence", "int", None,
                  help="runs of N rooms from 3 hearts instead, health carried over"),
            Param("no_save", "--no-save", "flag", False,
                  help="don't save the table to eval/sim_evals/"),
        ],
        outputs="printed, and eval/sim_evals/<timestamp>.json (read by the ledger)"),
    Command(
        "sim_fights", "Fights in the sim (WSL2)", "Training",
        "A policy's fights in fixed sim rooms, measured like the logged ones (What fights are "
        "made of): toughness, speeds, shots, warnings, causes of hits.",
        module="eval.sim_fights", side="wsl",
        params=[
            Param("policy", None, "str", None, required=True, help="run dir or .npz file"),
            Param("rooms", "--rooms", "int", 768),
            Param("max_steps", "--max-steps", "int", 1800, help="decisions per room, 15 a second"),
            Param("set", "--set", "lines", "", repeat_flag=True,
                  help="one sim.KEY=VALUE per line"),
            Param("json", "--json", "str", None, help="also write the measures to this file"),
        ]),

    # ---------------------------------------------------------------- dev
    Command("tests", "Tests", "Dev", "Run the test suite.", module="pytest",
            params=[Param("args", None, "str", "-q", help="extra pytest arguments")],
            outputs="printed"),
    Command("lint", "Lint", "Dev", "ruff check .", module="ruff",
            params=[Param("args", None, "str", "check .")], outputs="printed"),
    Command("golden", "Regenerate golden files", "Dev",
            "After an intended encoder change only.", module="tests.golden.regen",
            outputs="tests/golden/"),
    Command("mod_release", "Release the mod", "Dev",
            "Copy mod/ as of a commit into data/mod, which the game loads. Open games need "
            "`luamod isaac_agent` or a restart.", module="tools.mod_release",
            params=[Param("commit", None, "str", "HEAD", help="commit to install"),
                    Param("status", "--status", "flag", False,
                          help="only report what is installed and what the game loads")],
            outputs="data/mod"),
    Command("install_mod", "Install the mod", "Dev",
            "Junction the release folder data/mod into the game's mods folder.", side="shell",
            argv=["powershell", "-ExecutionPolicy", "Bypass", "-File",
                  "scripts/install_mod.ps1"],
            outputs="the game's mods folder"),
]

BY_ID = {c.id: c for c in COMMANDS}


def _args(cmd: Command, values: dict) -> list[str]:
    """Form values -> CLI arguments (without the interpreter and module)."""
    out: list[str] = []
    for p in cmd.params:
        v = values.get(p.name, p.default)
        if p.kind == "flag":
            if v in (True, "true", "on", 1, "1"):
                out.append(p.flag)
            continue
        if p.kind == "multi":
            items = [str(x) for x in (v or []) if str(x).strip()]
            if p.required and not items:
                raise ValueError(f"{p.name} needs at least one value")
            if items:
                out += ([p.flag] if p.flag else []) + items
            continue
        if p.kind == "lines":
            lines = [ln.strip() for ln in str(v or "").splitlines() if ln.strip()]
            for ln in lines:
                out += [p.flag, ln]
            continue
        if v is None or str(v).strip() == "":
            if p.required:
                raise ValueError(f"{p.name} is required")
            continue
        if p.kind == "int":
            v = str(int(v))
        elif p.kind == "float":
            v = str(float(v))
        elif p.kind == "choice" and p.choices and str(v) not in p.choices:
            raise ValueError(f"{p.name} must be one of {p.choices}")
        v = str(v).strip()
        if p.flag is None and cmd.module in ("pytest", "ruff"):
            out += shlex.split(v)      # free-form extra arguments
            continue
        # Skip values equal to the CLI default so the shown command stays short.
        if p.flag and not p.required and p.default is not None and v == str(p.default):
            continue
        out += [p.flag, v] if p.flag else [v]
    return out


def wsl_path(p: Path) -> str:
    s = str(p).replace("\\", "/")
    if len(s) > 1 and s[1] == ":":
        return f"/mnt/{s[0].lower()}{s[2:]}"
    return s


def build_argv(cmd: Command, values: dict) -> list[str]:
    if cmd.argv is not None:
        return list(cmd.argv)
    args = _args(cmd, values)
    if cmd.side == "wsl":
        script = (f"cd {shlex.quote(wsl_path(ROOT))} && PYTHONUNBUFFERED=1 "
                  f"{WSL_PYTHON} -m {cmd.module} {shlex.join(args)}")
        return ["wsl", "-d", WSL_DISTRO, "--", "bash", "-lc", script]
    return [sys.executable, "-u", "-m", cmd.module, *args]


def display(cmd: Command, values: dict) -> str:
    """The command line as the user would type it."""
    if cmd.argv is not None:
        return " ".join(cmd.argv)
    args = _args(cmd, values)
    line = f"python -m {cmd.module} {shlex.join(args)}".rstrip()
    if cmd.side == "wsl":
        return f"(WSL2) {WSL_PYTHON} -m {cmd.module} {shlex.join(args)}".rstrip()
    return line
