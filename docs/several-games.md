# Several games at once

Up to four copies of the game can be open on the laptop, each playing its own eval. Or some play evals while you use another.

| | Port | Save slot | Name in commands |
|---|---|---|---|
| **Game 1** | 8123 | 2 | nothing to add: it's the default |
| **Game 2** | 8125 | 3 | `--game 2` |
| **Game 3** | 8126 | 2 of its own set | `--game 3` |
| **Game 4** | 8127 | 3 of its own set | `--game 4` |
| Your own runs | – | 1 | the bot never belongs here |

**Four games have played at the same time (12-30): all four showed 28 updates/s in the status line a few minutes in.** Three were measured over longer stretches (12-24, below).

## Open them

Steam must be running. The same command opens the first game, then the next one:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/launch_game.ps1
```

On the dashboard: Run a command, "Open the game". In each copy, choose the save slot the script names and start a run. The status line at the bottom says `port 8125`, `port 8126` and so on; game 1's names no port.

Games 3 and 4: press a key at the title screen within two minutes. Only then does the game's log show which saves it uses, and without that the script closes the copy again.

Always open games 2 to 4 this way. Steam won't open another copy itself. Game 1 may also be opened from Steam.

**Once, before the first use of games 3 and 4:** give them your unlocks. The other games and Steam can stay open.

```powershell
uv run python -m tools.save_slots --extra same
```

## Run evals: use the queue

```powershell
python -m eval.evalq add candidate runs/<run>/best.npz
python -m eval.evalq start        # once; it keeps running in the background
python -m eval.evalq              # what each game is doing
```

There is nothing to choose. When one of games 2 to 4 is open and in a run, it takes the next job by itself. With none of them open, game 1 plays everything.

- **As many games help as there are jobs that can play now.** An endless eval is split into parts of 25 runs that different games can play at once; other jobs are never split, and the steps of one `candidate` wait for each other.
- Jobs from before this feature only play in game 1. Remove them and add them again to change that.
- Verdicts of jobs that played while another game was open say so. Checked with two games on 12-25: no sign that a second one makes play worse (V10 in `tasks-done.md`).

**Take one game back,** and hand it over again:

```powershell
python -m eval.evalq give --game 2       # after its current run; --now for right away
python -m eval.evalq resume --game 2
```

Without `--game`, all of them change hands.

## Run something yourself

Take that game back first (`give`), then add `--game 2` (or 3, 4) to any command that talks to the game. Without it, the command goes to game 1.

```powershell
python -m agent.run --task play --policy runs/<run>/best.npz --game 2
python -m eval.run_rooms --policy runs/<run>/best.npz --only 5 --game 2
python -m bridge.server --mode record --game 2
```

**Console commands** (`giveitem c245`, `goto s.boss.1010`, ...): type them in the terminal of the command that is connected to that game. They only reach that one.

Folders from game 2 are named `<time>-p8125...`, from game 3 `<time>-p8126...`, and so on.

## How many

| Per game | Processor | Memory in use | Memory reserved |
|---|---|---|---|
| The game | 0.25 of a core | 0.35–0.55 GB | 0.83 GB |
| Its eval | 0.06 of a core | 0.04 GB | 0.55 GB |

Measured on 12-24 with games 1 and 2, each open for nine hours. The laptop has 8 cores. **Memory is what runs out first:** each game with its eval reserves about 1.4 GB. With a training run in WSL going, 9 GB were left to reserve, so four games fit. The script refuses to open a copy when less than 2.5 GB are left (`-Force` overrides).

Two games kept their speed: about 29.6 updates/s each in the gauntlets, against 29.0 for one game the day before. With the bot playing game 3 as well for 2.4 minutes, and a training run in WSL going, the three made 28.9, 28.3 and 29.4 updates/s (games 1 and 2 made 29.3 and 28.8 in the ten minutes before game 3 was opened). For four, check with `python -m tools.perf data/eval/<session>`.

## Save slots

```powershell
python -m tools.save_slots                 # what's in each slot; changes nothing
python -m tools.save_slots --unlock same   # slots 2 and 3: a copy of slot 1
python -m tools.save_slots --unlock all    # the same, with everything unlocked
python -m tools.save_slots --extra same    # the saves of games 3 and 4 (or `all`)
```

For `--unlock`, finish or stop evals first, close every copy of the game, and exit Steam (menu Steam > Exit). For `--extra`, only games 3 and 4 have to be closed. The tool refuses otherwise. It backs up what it replaces to `data/save_backups/<time>/` and never writes to your slot 1. `--restore data/save_backups/<time>` puts slots 2 and 3 back.

- **`all` can add achievements to your Steam account,** for good, that you haven't earned: the game reports what a save has unlocked.
- **`all` changes the item pools.** Every endless eval so far was played with 521 of 641 achievements. Full runs with more unlocked don't compare with those, so the baselines have to be played again. Room suites and gauntlets hand out fixed items, so they should hardly be affected.

If Steam reports a cloud conflict afterwards, choose the local files.

### Where games 3 and 4 keep theirs

Steam's saves have three slots, and those are taken. With Steam Cloud off (`SteamCloud=0` in `options.ini`) the game uses another three: `persistentgamedata1.dat` to `3.dat` in `Documents\My Games\Binding of Isaac Repentance+`. All copies share `options.ini`, so the launcher

1. turns the setting off just for the start,
2. reads in the game's `log.txt` which saves the new copy loaded, and closes the copy if they are Steam's,
3. turns the setting on again, then and once more when that copy closes, since the game may write its settings then.

**Slot 1 of this set stays empty on purpose.** If Steam Cloud is ever left off, your slot looks empty and you notice at once, instead of playing on in the wrong file. That makes four games the limit. Pointing a copy at another folder isn't possible: the game asks Windows for your user folder and ignores `USERPROFILE`.

### What to avoid

- **Opening your own game while the launcher starts game 3 or 4.** It could load the other set. Wait for "Game 3 is open".
- **Changing options inside games 3 and 4.** That may save Steam Cloud as off until that copy closes.
- **Shutting down the laptop with game 3 or 4 open.** Steam Cloud can stay off.
- **The same slot of the same set in two copies.** They'd overwrite each other.
- **Playing your slot 1 while the queue can use game 1.** A game opened from Steam counts as game 1. `python -m eval.evalq give --game 1` first.

## When something is off

| What you see | Do this |
|---|---|
| A game sits on the death screen and the next job doesn't start (fixed 01-01, TASKS C50 and V28; a runner started before that still does it) | Look with `tools/game_keys.ps1 -Game <n> -Out <png>`, then `-Keys space` |
| "The new copy closed again" | Steam handed over to the open copy. Check that Steam is running, then try again |
| "The new copy went for Steam's saves" | Nothing was changed. If another copy was in its menu just then, that confused the check: try again |
| "The game's log doesn't say which saves" | Try again, and press a key when the title screen shows |
| **Your slot 1 is empty** in a game opened from Steam | Steam Cloud was left off, for example because the laptop shut down with game 3 open. Your saves are safe; don't start a new file there. Close the game, open it with the launcher as game 1 (that turns it on again), or set `SteamCloud=1` in `options.ini` |
| "Game 2 is open but not in a run" | Choose the save slot it names and start a run |
| A status line names no port, and it isn't game 1 | It wasn't opened by the script: close it and use the script |
| `python -m eval.evalq` says a game is "not looked after", or doesn't list game 3 | The runner is from before this feature: restart it |
| A command says the address is already in use | The queue or another command has that game: `give` it back first, or use another game |
| Evals run slowly | Check the fps: `python -m tools.perf data/eval/<session>`. Below about 28 updates/s, close one game |
