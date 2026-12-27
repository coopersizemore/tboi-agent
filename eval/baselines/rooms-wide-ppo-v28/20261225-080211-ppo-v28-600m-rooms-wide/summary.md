# Room eval: rooms-wide (bot)

- suite `rooms-wide` (fingerprint `674bed975d`)
- commit `52bead2`, schema v8
- fighter (low level, when the bot plays): ppo-v28-600m
- challenges played: 60/60
- cleared: **52/60** (normal 45/48, boss 7/12)
- depth 1: 10/10, hits per room 0.80
- depth 2: 9/10, hits per room 0.70
- depth 3: 9/10, hits per room 1.30
- depth 4: 8/10, hits per room 1.80
- depth 5: 9/10, hits per room 2.20
- depth 6: 7/10, hits per room 1.60
- outcomes: death 7, success 52, timeout 1
- not scored: empty (no enemies), setup_failed, retried
- goto variant mismatches: 0

| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |
|---|---|---|---|---|---|---|---|
| r001 | room | 1 | `d.939` | success | 0 | 0 | 4 |
| r002 | room | 2 | `d.546` | success | 0 | 0 | 22 |
| r003 | room | 3 | `d.994` | success | 2 | 2 | 12 |
| r004 | room | 4 | `d.260` | success | 1 | 2 | 5 |
| r005 | boss | 5 | `s.boss.3600` | success | 7 | 14 | 117 |
| r006 | room | 6 | `d.6` | death | 3 | 6 | 21 |
| r007 | room | 1 | `d.310` | success | 0 | 0 | 6 |
| r008 | room | 2 | `d.579` | success | 0 | 0 | 13 |
| r009 | room | 3 | `d.458` | success | 3 | 3 | 12 |
| r010 | boss | 4 | `s.boss.1092` | death | 4 | 8 | 15 |
| r011 | room | 5 | `d.247` | success | 1 | 2 | 8 |
| r012 | room | 6 | `d.72` | timeout | 0 | 0 | 120 |
| r013 | room | 1 | `d.656` | success | 3 | 3 | 5 |
| r014 | room | 2 | `d.181` | success | 0 | 0 | 18 |
| r015 | boss | 3 | `s.boss.1061` | success | 1 | 2 | 86 |
| r016 | room | 4 | `d.903` | success | 0 | 0 | 10 |
| r017 | room | 5 | `d.494` | success | 3 | 6 | 37 |
| r018 | room | 6 | `d.187` | success | 2 | 4 | 20 |
| r019 | room | 1 | `d.312` | success | 0 | 0 | 6 |
| r020 | boss | 2 | `s.boss.5271` | death | 3 | 6 | 55 |
| r021 | room | 3 | `d.997` | success | 0 | 0 | 25 |
| r022 | room | 4 | `d.906` | success | 0 | 0 | 26 |
| r023 | room | 5 | `d.495` | success | 2 | 4 | 10 |
| r024 | room | 6 | `d.32` | success | 2 | 4 | 30 |
| r025 | boss | 1 | `s.boss.5173` | success | 3 | 3 | 103 |
| r026 | room | 2 | `d.141` | success | 0 | 0 | 5 |
| r027 | room | 3 | `d.285` | death | 6 | 6 | 53 |
| r028 | room | 4 | `d.480` | success | 4 | 8 | 36 |
| r029 | room | 5 | `d.525` | success | 1 | 2 | 21 |
| r030 | boss | 6 | `s.boss.5130` | death | 3 | 6 | 156 |
| r031 | room | 1 | `d.200` | success | 0 | 0 | 3 |
| r032 | room | 2 | `d.368` | success | 0 | 0 | 11 |
| r033 | room | 3 | `d.150` | success | 0 | 0 | 11 |
| r034 | room | 4 | `d.460` | success | 3 | 3 | 18 |
| r035 | boss | 5 | `x.boss.0` | death | 4 | 8 | 143 |
| r036 | room | 6 | `d.3` | success | 1 | 2 | 8 |
| r037 | room | 1 | `d.80` | success | 0 | 0 | 4 |
| r038 | room | 2 | `d.658` | success | 0 | 0 | 20 |
| r039 | room | 3 | `d.59` | success | 0 | 0 | 8 |
| r040 | boss | 4 | `s.boss.6000` | death | 3 | 6 | 39 |
| r041 | room | 5 | `d.7` | success | 2 | 4 | 7 |
| r042 | room | 6 | `d.91` | success | 1 | 2 | 9 |
| r043 | room | 1 | `d.310` | success | 0 | 0 | 5 |
| r044 | room | 2 | `d.1096` | success | 0 | 0 | 3 |
| r045 | boss | 3 | `s.boss.1116` | success | 0 | 0 | 54 |
| r046 | room | 4 | `d.550` | success | 0 | 0 | 59 |
| r047 | room | 5 | `d.572` | success | 0 | 0 | 8 |
| r048 | room | 6 | `d.14` | success | 2 | 4 | 36 |
| r049 | room | 1 | `d.569` | success | 0 | 0 | 8 |
| r050 | boss | 2 | `s.boss.1066` | success | 4 | 4 | 146 |
| r051 | room | 3 | `d.565` | success | 1 | 1 | 5 |
| r052 | room | 4 | `d.954` | success | 3 | 3 | 13 |
| r053 | room | 5 | `d.464` | success | 1 | 2 | 30 |
| r054 | room | 6 | `d.98` | success | 1 | 2 | 39 |
| r055 | boss | 1 | `s.boss.5194` | success | 2 | 2 | 93 |
| r056 | room | 2 | `d.548` | success | 0 | 0 | 23 |
| r057 | room | 3 | `d.400` | success | 0 | 0 | 27 |
| r058 | room | 4 | `d.1020` | success | 0 | 0 | 10 |
| r059 | room | 5 | `d.103` | success | 1 | 2 | 5 |
| r060 | boss | 6 | `s.boss.3391` | success | 1 | 2 | 55 |
