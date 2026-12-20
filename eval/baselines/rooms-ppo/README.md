# Room-eval PPO result (M4)

The sim-trained PPO policy `runs/ppo-v12-400m/best.npz` (schema v6; sim v1.2, 100M steps from
scratch then 300M more, SPEC §16 M4) as the low-level fighter
(`python -m eval.run_rooms --policy runs/ppo-v12-400m/best.npz --repeat 3`), on the same suite as
`rooms-bc/` and `rooms-scripted/` (`eval/suites/rooms.toml`, 50 challenges: 40 rooms + 10
bosses; r041 spawns no enemies and isn't scored). The room controller and strategy are the scripted
ones; only the fight is the policy's. Three full runs on 2026-12-19, commit `9173f8a`.
Per-challenge results are copied here because `eval/results/` isn't tracked.

| | PPO (this) | BC (`rooms-bc`) | scripted (`rooms-scripted`) |
|---|---|---|---|
| cleared | **124/147 = 84%** (95% CI 78% to 89%); per run 39, 44, 41 of 49 | 70/147 = 48% | 140/147 = 95% |
| normal rooms | 106/117 | 70/117 | 114/117 |
| bosses | **18/30** | 0/30 | 26/30 |
| hits per room | **1.47** (p90 5) | 4.91 | 0.92 |
| deaths / timeouts | 18 / 5 | 74 / 2 | 4 / 3 |

vs BC: Fisher p < 0.001 on clears, permutation p < 0.001 on hits. **This meets M4's exit bar.**
vs scripted: still behind (Fisher p = 0.003, permutation p = 0.005). Full table vs BC:
[aggregate.md](aggregate.md).

## Where it fails

| challenge | room | enemies (EntityType) | result |
|---|---|---|---|
| r017 | d.117 | Host (27) | 0/3, all timeouts: Host is invulnerable while closed |
| r021 | d.402 | Death's Head (212), Fistulas (72, 73), Chargers (23) | 0/3, deaths |
| r026 | d.996 | Needles (881) | 1/3, deaths |
| r016 | d.355 | Boom Flies (25), Ticking Spider (250) | 2/3 |
| r022 | d.736 | Knights (41), Floating Knights (254), Black Bony (277) | 2/3, timeout |
| r029 | d.749 | Hive (22), Chargers, flies | 2/3, timeout |
| r020 | boss 1118 | Dingle (261) | 0/3 |
| r025 | boss 4013 | Famine (63) | 0/3 |
| r035 | boss 5250 | Reap Creep (900) | 0/3 |
| r010 | boss 2030 | Loki (69) | 1/3 |
| r050 | boss 4021 | Pestilence (64) | 2/3 |

Two kinds of enemy the sim doesn't have account for most of it: enemies that can't be hurt part
of the time or from some sides (Host, Death's Head, Knights) and enemies or bosses that charge in
straight lines (Chargers, Dingle, Famine). Sim enemies are always vulnerable and never dash.
