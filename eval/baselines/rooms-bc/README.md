# Room-eval BC baseline

The M3 behavior-cloning policy `runs/m3-first-prev-false` (schema v5) as the low-level fighter
(`python -m eval.run_rooms --policy runs/m3-first-prev-false --repeat 3`), on the same room suite
as `rooms-scripted/` (`eval/suites/rooms.toml`, 50 challenges: 40 rooms + 10 bosses). The room
controller and strategy are the scripted ones; only the fight is the policy's. Three full runs
on 2026-12-19, commits `ac3b1b1` (run 1) and `f581e86` (runs 2-3; that commit only added the
`--repeat` flag). Per-challenge results are copied here because `eval/results/` isn't tracked.

| | BC (this) | scripted (`rooms-scripted`) |
|---|---|---|
| cleared | **70/147 = 48%** (95% CI 40% to 56%); per run 23, 23, 24 of 49 | 140/147 = 95% |
| normal rooms | 70/117 | 114/117 |
| bosses | **0/30** | 26/30 |
| hits per room | **4.91** (p90 10) | 0.92 |
| deaths | 74 | 4 |
| not scored | r041 (no enemies spawn), as for the scripted bot | |

Both gaps are significant (Fisher p < 0.001 on clears, permutation p < 0.001 on hits).
Full table: [aggregate.md](aggregate.md).

## Reading it

- **This is the M4 bar.** M4's exit asks a sim-trained policy to improve on BC in this suite.
  Compare 3 runs of the candidate with `eval.aggregate eval/baselines/rooms-bc/2* --vs <ts1> <ts2> <ts3>`.
  With BC at 48%, clears can show a candidate is better: 88/147 or more is significant
  (Fisher p < 0.05). Hits per room is the finer measure.
- **Schema:** these runs are schema v5. Since v6 (2026-12-19) the encoder reports enemy and
  projectile velocities correctly, and v5 policies no longer load. `runs/m3-first-v6` is the
  same data and settings retrained on v6 and matches offline. It hasn't been run in the game.
  If a candidate lands close to this baseline, re-run BC as `m3-first-v6` (3 runs) before
  calling it.
- **What BC does in the game:** it clears about half the normal rooms (of the 39 scored, 18 in
  all three runs and 10 in none) and dies in every boss fight. It takes about 5 hits per room, against the
  scripted bot's 1. One challenge (r016, run 3) ended `left`: the room controller left the room
  mid-fight.
