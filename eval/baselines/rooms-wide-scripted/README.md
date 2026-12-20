# Room-eval result on `rooms-wide`: scripted bot

The scripted combat bot (`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3`), three full runs
on 2026-12-20, commit `05b4ae4`. `rooms-wide` has 60 challenges, 10 per chapter, on every floor kind including the
alt paths (Basement to The Chest / Dark Room); 12 are bosses.
r040 (Mother, Corpse II) is "empty" in every run: its boss is through a trapdoor, which the eval only follows
since `21c89af`. So 59 scored challenges per run.

| | scripted (this) | ppo-v13-200m (`rooms-wide-ppo-v13`) |
|---|---|---|
| cleared | **142/177 = 80%**; per run 46, 47, 49 | 135/177 = 76%; per run 41, 46, 48 |
| bosses | **16/33** | 10/33 |
| hits per room | **1.65** | 2.18 |
| by chapter (1-6) | 27, 25, 26, 20/27, 21, 23 of 30 | 28, 24, 20, 22/27, 22, 19 of 30 |

Fisher p = 0.44 on clears; permutation p = 0.017 on hits per room (scripted takes fewer). Full table:
[aggregate.md](aggregate.md) ("Baseline" is scripted, "Candidate" is v13).
Run 1 stalled 7.4 h on The Lamb's "victory lap?" prompt after r030 (results unaffected; fixed in `20cd745`).
