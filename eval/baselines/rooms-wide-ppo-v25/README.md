# Room-eval result on `rooms-wide`: ppo-v25-1200m (the default since 2026-12-23; not clearly better than v22)

`runs/ppo-v25-1200m/best.npz` (v24's best + 1.2B steps on sim v1.14, lr 1e-4) as the fighter:
`python -m eval.run_rooms --suite eval/suites/rooms-wide.toml --repeat 3 --policy runs/ppo-v25-1200m/best.npz`,
three full runs on 2026-12-22, played from a separate copy of the code at commit `0879b4b` (mod 0.3.6), before the
controller fixes C1-C5. The summaries name another commit (`a53ca6b`, dirty): that was the main folder's, not the code
that played. All 60 rooms count, Mother (r040) included.

| | ppo-v25 (this) | ppo-v24 | ppo-v22 |
|---|---|---|---|
| cleared | 151/180 (48, 53, 50) | 148/180 | 147/180 |
| normal rooms | 131/144 | 131/144 | 130/144 |
| bosses | 20/36 | 17/36 | 17/36 |
| hits per room | 1.53 | 1.57 | 1.59 |
| hits per boss room / normal room | 2.83 / 1.20 | 3.17 / 1.17 | 3.17 / 1.19 |

Paired by room against v22 ([aggregate-vs-v22.md](aggregate-vs-v22.md)): clears +2.2 points (-2.8 to +7.2, p = 0.54),
hits -0.06 (-0.25 to +0.13, p = 0.59). Only hits per boss room stand out (-0.33, p = 0.044; 12 rooms, one of six
measures, and p = 0.18 against v24), so treat that as a hint.

Hits from the mechanics v1.14 added barely moved, v22 -> v24 -> v25 over 180 rooms: lasers 60 -> 66 -> 54 (Vis Versa
18 -> 16 -> 16), explosions 16 -> 19 -> 15. [triage.md](triage.md) has the rest.
