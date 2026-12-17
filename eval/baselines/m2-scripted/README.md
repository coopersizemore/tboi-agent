# M2 scripted baseline

The number every M3+ policy is compared against (SPEC §14.3). Three full runs of
the basement floor suite (`eval/suites/basement.toml`, 10 seeds, Isaac, normal,
success = leaving Basement 2), all on commit `8752b8c` with mod 0.3.0 and schema v4.
Recorded 2026-12-17. The raw logs are in `data/eval/<ts>/` on the game machine;
the per-seed results are copied here because `eval/results/` isn't tracked.

| | |
|---|---|
| success | **11/30 = 37%** (95% CI 22% to 54%); per run 6/10, 3/10, 2/10 |
| floors cleared per run | 1.03 |
| deaths | 19: 10 on Basement 1, 9 on Basement 2 |
| hits per room | mean of runs 0.43, p90 0.71; pooled 0.30 |
| hits by tier | low (combat) 198, mid 14 |
| stuck / door fails / timeouts | 0 / 0 / 0 |

Full breakdown with per-seed success: [aggregate.md](aggregate.md).

## Reading it

- **The suite is noisy.** Same commit, same seeds: 6/10, then 3/10, then 2/10.
  The game's RNG depends on the exact inputs, so a run diverges from the first
  room on. Never judge a policy on one 10-seed run.
- **Against 11/30, a candidate needs about 20/30 to be clearly better on success**
  (Fisher exact p < 0.05), and about 3/30 to be clearly worse. Smaller changes
  have to show up in hits per room, or better in the room suite (SPEC §14.1).
- **Seeds differ a lot in difficulty.** D2YC passed 3/3. J7ZG, A7YQ, NTD0 and 7QFD
  passed 0/3. Compare per seed (the `--vs` table) as well as pooled.
- **Hits per room favors early deaths** (dying in room 3 after 6 hits reads as 2.0).
  Use it next to success, not instead of it.

## What the scripted bot is bad at (what BC should beat)

All from auditing these runs (`isaac-agent-debugging/scripts/audit_run.py`):
- **Contact hits from chasers:** most damage. Swarms of flies, Gapers and Gushers
  corner it (Q160 and 93AA in run `122454`).
- **Hitbox overlap freeze (known bug, left in on purpose so the baseline stays
  fixed):** when Isaac stands within about 7 units of a rock or poop edge, the
  fighter's corner check counts his current spot as blocked. Nearly every move
  then looks equally "stuck", and he holds still. Q160 in `122454` stood still for
  about 190 frames under a poop while a fly swarm killed him. About 250 combat
  steps in 30 runs.
- **Dead-end pockets:** firing spots ignore escape routes.
- **Bosses: 15 of the 19 deaths were in the boss room.** Last hits: The Haunt 3,
  boss projectiles 3, Monstro 2, Famine 2, and one each from Gemini, Baby Plum, a
  Ragling, an attack fly and a troll bomb. The other 4 deaths were in normal rooms.
  The room suite should include the Basement bosses.

## Comparing a new policy

Run the suite three times with the candidate, then:

```
python -m eval.aggregate eval/baselines/m2-scripted/* --vs <ts1> <ts2> <ts3>
```

If the scripted room controller or strategy changes in a way both bots use,
re-run this baseline: otherwise the comparison mixes two changes.
