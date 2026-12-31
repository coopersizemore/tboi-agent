# Room-eval result on `rooms-wide`: ppo-v13-200m

`runs/ppo-v13-200m/best.npz` (sim v1.3) as the fighter:
`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3 --policy runs/ppo-v13-200m/best.npz`,
three full runs on 2026-12-20, commit `cb054e5`. The comparison with the scripted bot is in
[../rooms-wide-scripted/README.md](../rooms-wide-scripted/README.md); the failure triage of these runs is
[triage.md](triage.md) (labels as of sim v1.6, see docs/sim-history.md "Sim v1.6").

- cleared 135/177 = 76% (per run 41, 46, 48), bosses 10/33, hits per room 2.18, 40 deaths, 9 stuck.
- r040 (Mother) unscored ("empty") in every run.
