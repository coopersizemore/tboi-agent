# Room-eval result on `rooms-wide`: ppo-v20-200m (best policy from 2026-12-21)

`runs/ppo-v20-200m/best.npz` (sim v1.11: boss stomps; fine-tuned v13 → … → v17 → v18 (v1.9 lasers, bombs,
path hint, schema v7) → v19 (v1.10 homing/curving shots, worms, orbiters) → v20, 200M steps each, lr 1e-4)
as the fighter:
`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3 --policy runs/ppo-v20-200m/best.npz`,
three full runs on 2026-12-21, commit `46698f4`. Failure triage: [triage.md](triage.md).

- cleared 147/177 = 83% without r040 (per run 50, 47, 50 of 60 with r040; r040, Mother, is a death in every
  run), normal rooms 130/144, bosses 17/33, hits per room 1.68.
- Comparisons drop r040, as for v17 (v13 and scripted scored it "empty" before the trapdoor fix).

| | ppo-v20 (this) | ppo-v19 | ppo-v18 | ppo-v17 (`rooms-wide-ppo-v17`) | scripted (`rooms-wide-scripted`) |
|---|---|---|---|---|---|
| cleared (no r040) | 147/177 | 145/177 | 139/177 | 140/177 | 142/177 |
| normal rooms | 130/144 | 131/144 | 128/144 | 124/144 | 126/144 |
| bosses | 17/33 | 14/33 | 11/33 | 16/33 | 16/33 |
| hits per room | 1.68 | 1.70 | 1.83 | 1.86 | 1.65 |

vs v17: Fisher p = 0.42, hits permutation p = 0.41 ([aggregate-vs-v17.md](aggregate-vs-v17.md)).
vs scripted: Fisher p = 0.58, hits permutation p = 0.89 ([aggregate-vs-scripted.md](aggregate-vs-scripted.md)).
vs v19: p = 0.89 / 0.96 ([aggregate-vs-v19.md](aggregate-vs-v19.md)).

Adopted as the best fighter: the most clears and boss wins of any fighter so far, hits level with
scripted; not a clear difference with 3 runs. In triage vs v19: stomp-shadow contact hits 25 → 15,
boss-pattern hits 98 → 72. Run 1 had a 3.7 h pause (the game sent nothing 05:06-08:47) that didn't
affect the results.
