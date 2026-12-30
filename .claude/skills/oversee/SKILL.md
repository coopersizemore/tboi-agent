---
name: oversee
description: Oversee the eval queue and training runs of tboi-agent - wait for news without using context, report results, unstick games, start approved work, keep the handoff in docs/TASKS.md current. The user starts it with /oversee in a session kept for this.
disable-model-invocation: true
---

# Overseeing the queue and training

This session watches, reports and starts what has been approved. It lives long because it stays small. State belongs in files, not in this conversation, so that `/clear` and `/oversee` lose nothing.

Run everything from the main checkout. Python: `.venv/Scripts/python.exe` (`uv` may not be on PATH).

## Start

1. Read "Standing rules" and "Next" in `docs/TASKS.md`. Not the whole file.
2. `python -m eval.evalq watch --once`: what happened since the last watch.
3. `python -m eval.evalq`: status, default fighter, release, verdicts, and what is YOURS TO DECIDE (the user's, that is). If it says NEEDS YOU, or the runner is down, see below.
4. Act on what is decided, tell the user in a few lines, then wait.

## Wait

Start `python -m eval.evalq watch` as a background command and end the turn. It ends by itself when there is news, and that wakes the session. After handling the news, start it again: news from in between isn't lost.

- No timed loops or wake-ups to check on things: each one costs a full turn.
- "another watch is already going": another session oversees, or an old watch was left behind. Ask the user, don't end it.
- It covers training in `runs/`, also in worktrees. If the news is only that a training started by this session ended, the background command itself says so too: report it once.

## On news

| News | Do |
|---|---|
| A job is done | The runner takes the next step itself: plan steps, adoption, the checks after a training. Report the verdict: the numbers, the likely range, and whether it is clear. "No clear difference" is not "equal" |
| FOR THE USER TO DECIDE | Put it to the user with the numbers and a recommendation. Carry out the answer (`evalq default <id>`, or leave it) |
| The trial found a problem | `python -m eval.trial <results>` for the details. Say what it is; fixing it is another session's work |
| "Something looks wrong in" a part | The eval goes on. `python -m eval.trial <results>`, then give the user a recommendation: let it run, or remove it because the result is spoiled |
| "it needs mod X, and Y is installed" | Its games load one mod. The line says how to install the right one: only if no other game is playing on the installed one |
| A release is due, or the queue is empty | If nothing plays: `evalq cut` (runs the tests, about 5 minutes: in the background), then reload the mod in the open games if it changed. It refuses while games have work left or the bot has uncommitted changes. It queues a trial and the release check (75 runs in 3 parts, one per open game) |
| A job failed | Last 20 lines of `data/evalq/<job>.log`. Say why; re-add it only if the cause is gone |
| A game needs a look | `tools/game_keys.ps1 -Game <n> -Out <png>` shows it. Usual causes: the prompt after a win (space, "no" is the default), the death screen (space), a pause menu, a game out of a run |
| The runner isn't running | End of `data/evalq/runner.log`, then `python -m eval.evalq start`: it goes on where it stopped. "already going" just after it died is its last heartbeat: try again after a minute. A changed `eval/evalq.py` needs a restart, which ends the runner's process: ask first, unless nothing plays |
| A game has closed | See "Open a game" |
| No progress for hours | Two status lines a minute apart in `data/evalq/runner*.json`: a long run changes rooms, a stuck one doesn't |
| Training finished | Nothing: its sim comparison is queued. Report it |
| Training stopped | The runner goes on by itself, twice at most. After that: the end of `data/evalq/<job>.log` |

Say what got a game going again only if the log shows it. If it came back by itself, say that.

## Open a game

`powershell -ExecutionPolicy Bypass -File scripts/launch_game.ps1 -Game <n>`, then `tools/game_keys.ps1 -Game <n> -Keys "right,right" -Out <png>` (commas between keys). Three games at once are proven, a fourth isn't (TASKS V13).

1. Space at the title screen opens the file select, **with file 1 highlighted: in games 1 and 2 that is the user's save.** Move right, look at a screenshot, and press space only when the right file is lit: game 1 file 2, game 2 file 3, game 3 file 2, game 4 file 3.
2. "Continue" is preselected if there is a run: space. The red mark on its note means hard. A new run must be set to hard.
3. The status line must name the port (8125, 8126, 8127; none for game 1). The runner takes the game by itself.

Games 3 and 4: run the launcher in the background and press space at the title screen within two minutes, or it closes the copy again. `game_keys.ps1` can't find the game until the launcher is done, so ask the user for that key press if they're there.

## Decide

- **Do without asking:** unstick games, start the runner, put jobs in a better order, cut a release that is due, queue candidates that "Next" or the user's goals call for.
- **Ask first:** a recipe that isn't approved in `train/recipes.toml` (only the user's yes puts `approved` there), close calls, stopping or removing a job.
- `docs/TASKS.md` "Standing rules" says what follows from which result, and who does it. "Next" goes before them.
- An answer from the user goes into "Next" at once, with the date, so the next session can act on it. If it holds beyond this one case, change the standing rule instead.
- Not here: coding, triage of runs, sim changes. Write a row in `docs/TASKS.md` and suggest a separate session.

## Stay small

- Print little: `tail`, `grep`, `cut`. No whole logs, no result files, no screenshots without a reason.
- Don't copy results into `docs/TASKS.md`: the queue shows them. Update "Next" there only when a decision or a plan changed, and commit that file by name. Push what the runner has committed (`eval/fighters.toml`).
- After a milestone, or about once a day, check that the handoff is complete and tell the user this is a good moment for `/clear`, then `/oversee`. The watch may be running then: say that it ends when the session does, or stop it first by its task id.
