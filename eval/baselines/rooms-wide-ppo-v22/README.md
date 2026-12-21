# Room-eval result on `rooms-wide`: ppo-v22-200m (best policy from 2026-12-21)

`runs/ppo-v22-200m/best.npz` (sim v1.13: procedural volleys; fine-tuned from v20's best, 200M steps, lr 1e-4;
lineage v12 → v13 → … → v20 → v22) as the fighter:
`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3 --policy runs/ppo-v22-200m/best.npz`,
three full runs on 2026-12-21, commit `2a9520e`. Failure triage: [triage.md](triage.md).

- cleared 147/177 = 83% without r040 (per run 49, 49, 49 of 59), normal rooms 130/144, bosses 17/33,
  hits per room 1.56 (277 hits; v20 298).
- Comparisons drop r040 (Mother), as for v17 and v20.

| | ppo-v22 (this) | ppo-v21 | ppo-v20 (`rooms-wide-ppo-v20`) | scripted (`rooms-wide-scripted`) |
|---|---|---|---|---|
| cleared (no r040) | 147/177 | 142/177 | 147/177 | 142/177 |
| normal rooms | 130/144 | 129/144 | 130/144 | 126/144 |
| bosses | 17/33 | 13/33 | 17/33 | 16/33 |
| hits per room | 1.56 | 1.68 | 1.68 | 1.65 |
| hits in boss rooms | 105 | 129 | 112 | – |
| hits in normal rooms | 172 | 169 | 186 | – |

vs v20: Fisher p = 1.00, hits permutation p = 0.59 ([aggregate-vs-v20.md](aggregate-vs-v20.md)).
vs v21: p = 0.58 / 0.59 ([aggregate-vs-v21.md](aggregate-vs-v21.md)).
vs scripted: p = 0.58 / 0.70 ([aggregate-vs-scripted.md](aggregate-vs-scripted.md)).

Adopted as the best fighter: the same clears and boss wins as v20, with the fewest hits of any fighter so far,
in both boss and normal rooms. None of these differences is clear with 3 runs. Boss-room hits by cause,
v20 → v22: boss projectiles 31 → 43, boss contact 32 → 35, lasers 25 → 14, minion contact 12 → 6. The
procedural volleys did not reduce boss-projectile hits.
