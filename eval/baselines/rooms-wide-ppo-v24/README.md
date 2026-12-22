# Room-eval result on `rooms-wide`: ppo-v24-1200m (not adopted)

`runs/ppo-v24-1200m/best.npz` (v22's best + 1.2B steps, sim v1.13, lr 1e-4) as the fighter:
`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3 --policy runs/ppo-v24-1200m/best.npz`,
three full runs on 2026-12-22. The code was loaded at commit `9db0dc3`; later runs' summaries may name
`35daf9e`, which was committed while they played. Comparisons drop r040 (Mother).

| | ppo-v24 (this) | ppo-v22 |
|---|---|---|
| cleared | 148/177 (50, 50, 48) | 147/177 (49, 49, 49) |
| normal rooms | 131/144 | 130/144 |
| bosses | 17/33 | 17/33 |
| hits per room | 1.54 | 1.56 |
| hits per boss room / normal room | 3.18 / 1.17 | 3.18 / 1.19 |

Fisher p = 1.00, hits permutation p = 0.94 ([aggregate-vs-v22.md](aggregate-vs-v22.md)): no difference, although
v24 took about 13-16% fewer hits than v22 in the sim. Boss-room hits by cause, v22 -> v24: boss projectiles
43 -> 38, boss contact 35 -> 26, lasers 14 -> 27, explosions 6 -> 7, minion contact 6 -> 6.

[triage.md](triage.md) was made with the sim v1.14 labels, but v24 trained on v1.13: wall creeps, aligned beams
and exploding walkers were not in its sim.
