# Two games at once

Two copies of the game can be open on the laptop, each playing its own eval. Or one plays evals while you use the other.

| | Port | Save slot | Name in commands |
|---|---|---|---|
| **Game 1** | 8123 | 2 | nothing to add: it's the default |
| **Game 2** | 8125 | 3 | `--game 2` |
| Your own runs | – | 1 | the bot never belongs here |

## Open them

Steam must be running. The same command opens the first game, then the second:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/launch_game.ps1
```

On the dashboard: Control page, "Open the game". In each copy, choose its save slot and start a run. Game 2's status line, at the bottom, says `port 8125`; game 1's names no port.

Always open game 2 this way. Steam won't open a second copy itself. Game 1 may also be opened from Steam.

## Run evals: use the queue

```powershell
python -m eval.evalq add candidate runs/<run>/best.npz
python -m eval.evalq start        # once; it keeps running in the background
python -m eval.evalq              # what each game is doing
```

There is nothing to choose. When game 2 is open and in a run, it takes the next job by itself. When it isn't, game 1 plays everything, as before.

- One job is never split over two games, and the steps of one `candidate` wait for each other. So two games help when two or more jobs are waiting.
- Jobs added before this feature was committed only play in game 1. Remove them and add them again to change that.
- Verdicts of jobs that played while the other game was open say so. Whether that changes results is not checked yet (TASKS V10).

**Take one game back,** and hand it over again:

```powershell
python -m eval.evalq give --game 2       # after its current run; --now for right away
python -m eval.evalq resume --game 2
```

Without `--game`, both change hands.

## Run something yourself

Take that game back first (`give`), then add `--game 2` to any command that talks to the game. Without it, the command goes to game 1.

```powershell
python -m agent.run --task play --policy runs/<run>/best.npz --game 2
python -m eval.run_rooms --policy runs/<run>/best.npz --only 5 --game 2
python -m bridge.server --mode record --game 2
```

**Console commands** (`giveitem c245`, `goto s.boss.1010`, ...): type them in the terminal of the command that is connected to that game. They only reach that one.

Folders from game 2 are named `<time>-p8125...`.

## Save slots

```powershell
python -m tools.save_slots                 # what's in each slot; changes nothing
python -m tools.save_slots --unlock same   # slots 2 and 3: a copy of slot 1
python -m tools.save_slots --unlock all    # the same, with everything unlocked
```

Finish or stop evals first, close every copy of the game, and exit Steam (menu Steam > Exit). The tool refuses while either is running. It backs up every save to `data/save_backups/<time>/` and never writes to slot 1. `--restore data/save_backups/<time>` undoes it.

- **`all` can add achievements to your Steam account,** for good, that you haven't earned: the game reports what a save has unlocked.
- **`all` changes the item pools.** Every endless eval so far was played in slot 1, with 521 of 641 achievements. Full runs with more unlocked don't compare with those, so the baselines have to be played again. Room suites and gauntlets hand out fixed items, so they should hardly be affected.

If Steam reports a cloud conflict afterwards, choose the local files.

## When something is off

| What you see | Do this |
|---|---|
| "The new copy closed again" | Steam handed over to the open copy. Check that Steam is running, then try again |
| "Game 2 is open but not in a run" | Choose save slot 3 and start a run |
| Game 2's status line names no port | It wasn't opened by the script: close it and use the script |
| `python -m eval.evalq` says game 2 is "not looked after" | The runner is from before this feature: restart it |
| A command says the address is already in use | The queue or another command has that game: `give` it back first, or use the other game |
| Evals run slowly | Check the fps: `python -m tools.perf data/eval/<session>`. Below about 28 updates/s, close one game |
