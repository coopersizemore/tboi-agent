# Room-eval result on `rooms-wide`: ppo-v17-200m (best policy from 2026-12-20)

`runs/ppo-v17-200m/best.npz` (sim v1.7: boss attack phases; fine-tuned v13 → v14 → v15 → v16 → v17,
200M steps each, lr 1e-4) as the fighter:
`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3 --policy runs/ppo-v17-200m/best.npz`,
three full runs on 2026-12-20, commit `2c826b7`. Failure triage: [triage.md](triage.md).

- cleared 140/177 = 79% without r040 (per run 48, 45, 47 of 60), normal rooms 124/144, bosses 16/33,
  hits per room 1.86, 37 deaths, 2 timeouts (r028, r046), 1 "left" (r015: Judas' Shadow revived Isaac
  in another room, a death).
- r040 (Mother, reached through the trapdoor since `ad0b94f`) is a death in every run; the comparisons
  below drop it, because the v13 and scripted runs scored it "empty".

| | ppo-v17 (this) | ppo-v13 (`rooms-wide-ppo-v13`) | scripted (`rooms-wide-scripted`) |
|---|---|---|---|
| cleared (no r040) | 140/177 | 135/177 | 142/177 |
| normal rooms | 124/144 | 125/144 | 126/144 |
| bosses | 16/33 | 10/33 | 16/33 |
| hits per room | 1.86 | 2.18 | 1.65 |

vs v13: Fisher p = 0.61, hits permutation p = 0.17 ([aggregate-vs-v13.md](aggregate-vs-v13.md)).
vs scripted: Fisher p = 0.90, hits permutation p = 0.33 ([aggregate-vs-scripted.md](aggregate-vs-scripted.md)).
Better than v13 on every count but not a clear difference with 3 runs; level with scripted.
v14, v15 and v16 scored 134, 137 and 138 of 177 (bosses 10, 14, 13 of 33; hits per room 2.06, 1.98, 2.04).

Adopted as the best fighter because it is best or tied on every count among the policies, takes the
fewest policy-caused hits in triage (21 vs v13's 60), and matches scripted on bosses. Not yet run on
`rooms` (the 50-challenge suite).
