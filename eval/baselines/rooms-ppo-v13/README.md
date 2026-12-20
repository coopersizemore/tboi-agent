# Room-eval result: ppo-v13-200m (M4)

`runs/ppo-v13-200m/best.npz` (sim v1.3, which adds chargers and enemies that can't always be hurt; 200M steps from
`ppo-v12-500m-boot`) as the low-level fighter:
`python -m eval.run_rooms --policy runs/ppo-v13-200m/best.npz --repeat 3`, on `eval/suites/rooms.toml`.
Three full runs on 2026-12-19/20, commit `bf3c584` (dirty: another session's uncommitted edits). The room controller
includes the Host fix (it keeps fighting enemies that can't be hurt yet instead of waiting), so r017 is not a
pure policy comparison.

| | ppo-v13-200m (this) | ppo-v12-400m (`rooms-ppo`) | scripted |
|---|---|---|---|
| cleared | **133/147 = 90%** (CI 85% to 94%); per run 43, 44, 46 | 124/147 = 84% | 140/147 = 95% |
| bosses | **23/30** | 18/30 | 26/30 |
| hits per room | **1.33** | 1.47 | 0.92 |
| deaths / timeouts | 11 / 3 | 18 / 5 | 4 / 3 |

vs ppo-v12-400m: Fisher p = 0.16 on clears, permutation p = 0.55 on hits (better, but not a clear difference
with 3 runs). Full table: [aggregate.md](aggregate.md) (its "Baseline" is this policy, "Candidate" is ppo-v12-400m).

Gains: r010 Loki 3/3 (was 1/3), r017 Host 2/3 (0/3), r020 Dingle 2/3 (0/3), r021 Death's Head 2/3 (0/3),
r025 Famine 2/3 (0/3), r016 3/3, r029 3/3. Losses: r022 Knights 1/3 (2/3; two timeouts), r015 boss 2/3 (3/3),
r043 2/3 (3/3). Unchanged failures: r035 Reap Creep 0/3, r026 Needles 1/3.
