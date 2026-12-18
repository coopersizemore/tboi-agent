# Room-eval scripted baseline

The scripted bot (`AgentController("fight")`) on the room suite (`eval/suites/rooms.toml`,
50 challenges: 40 rooms + 10 bosses, depth 1-3, 2×depth random items, at most one active).
Three full runs, all on commit `91efd55` with mod 0.3.2 and schema v5. Recorded 2026-12-18.
The raw logs are in `data/eval/<ts>/` on the game machine. The per-challenge results are
copied here because `eval/results/` isn't tracked.

| | |
|---|---|
| cleared | **140/147 = 95%** (95% CI 90% to 98%); per run 49/49, 46/49, 45/49 |
| normal rooms | 114/117 (3 timeouts) |
| bosses | 26/30 (4 deaths) |
| hits per room | 0.92 (p90 3); by run 0.71, 0.94, 1.10 |
| not scored | r041 `d.342` (no enemies spawn: "empty" in all 3 runs) |
| goto variant mismatches / setup failures | 0 / 0 |

Full table: [aggregate.md](aggregate.md). The game ran at full speed (30 fps) in all three runs.

## Reading it

- **Success is near the ceiling.** With 95% cleared, success can only show a candidate is
  *worse* (129/147 or below is clearly worse at p < 0.05). To show it's *better*, use
  **hits per room**, compared with the permutation test in `eval.aggregate --vs`.
- **Hits per room varies between runs of the same bot** (0.71 to 1.10), so always run 3 times.
- **Room challenges are much easier than floors.** Each one is a single fight with fresh health,
  and there's no navigation or floor strategy. Use them for combat quality and the floor suite
  (`m2-scripted`) for the whole game.

## Where the scripted bot fails

- **Enemies that are invulnerable most of the time:** r017 (`d.117`, two Hosts, 2 timeouts)
  and r022 (`d.736`, Knights, which can only be hit from behind, 1 timeout). The fighter
  keeps shooting into the invulnerable side. One r022 timeout ended with no NPCs in the
  observation but the room still not clear, so something that blocks the clear isn't
  extracted [VERIFY].
- **Bosses:** Reap Creep (r035, `s.boss.5250`, 2 deaths, mostly from projectiles) and
  Gemini (r040, `s.boss.2053`, 2 deaths, mostly contact hits).

## Comparing a new policy

```
python -m eval.run_rooms                    # 3 times, the candidate driving
python -m eval.aggregate eval/baselines/rooms-scripted/2* --vs <ts1> <ts2> <ts3>
```

`eval.aggregate` leaves the unscored outcomes (empty, setup_failed, retried) out of the rates.
If the suite is regenerated (new catalog or generator), this baseline no longer applies.
Re-run it.
