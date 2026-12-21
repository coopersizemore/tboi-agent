# Room eval: rooms-wide (bot)

- suite `rooms-wide` (fingerprint `674bed975d`)
- commit `2c826b7`, schema v6
- fighter (low level, when the bot plays): ppo-v17-200m
- challenges played: 60/60
- cleared: **47/60** (normal 42/48, boss 5/12)
- depth 1: 9/10, hits per room 1.30
- depth 2: 9/10, hits per room 0.60
- depth 3: 8/10, hits per room 3.00
- depth 4: 8/10, hits per room 2.00
- depth 5: 8/10, hits per room 2.40
- depth 6: 5/10, hits per room 3.10
- outcomes: death 13, success 47
- not scored: empty (no enemies), setup_failed, retried
- goto variant mismatches: 0

| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |
|---|---|---|---|---|---|---|---|
| r001 | room | 1 | `d.939` | success | 0 | 0 | 3 |
| r002 | room | 2 | `d.546` | success | 0 | 0 | 17 |
| r003 | room | 3 | `d.994` | success | 2 | 3 | 20 |
| r004 | room | 4 | `d.260` | success | 1 | 2 | 4 |
| r005 | boss | 5 | `s.boss.3600` | death | 9 | 18 | 67 |
| r006 | room | 6 | `d.6` | death | 3 | 6 | 28 |
| r007 | room | 1 | `d.310` | success | 0 | 0 | 6 |
| r008 | room | 2 | `d.579` | success | 0 | 0 | 7 |
| r009 | room | 3 | `d.458` | death | 6 | 6 | 11 |
| r010 | boss | 4 | `s.boss.1092` | death | 4 | 8 | 18 |
| r011 | room | 5 | `d.247` | success | 1 | 2 | 5 |
| r012 | room | 6 | `d.72` | death | 3 | 6 | 54 |
| r013 | room | 1 | `d.656` | success | 3 | 3 | 4 |
| r014 | room | 2 | `d.181` | success | 2 | 2 | 9 |
| r015 | boss | 3 | `s.boss.1061` | success | 4 | 5 | 65 |
| r016 | room | 4 | `d.903` | success | 0 | 0 | 19 |
| r017 | room | 5 | `d.494` | success | 2 | 4 | 32 |
| r018 | room | 6 | `d.187` | death | 3 | 6 | 11 |
| r019 | room | 1 | `d.312` | success | 0 | 0 | 9 |
| r020 | boss | 2 | `s.boss.5271` | death | 3 | 6 | 21 |
| r021 | room | 3 | `d.997` | success | 2 | 2 | 23 |
| r022 | room | 4 | `d.906` | success | 1 | 2 | 19 |
| r023 | room | 5 | `d.495` | success | 3 | 6 | 14 |
| r024 | room | 6 | `d.32` | death | 5 | 10 | 15 |
| r025 | boss | 1 | `s.boss.5173` | success | 4 | 4 | 63 |
| r026 | room | 2 | `d.141` | success | 0 | 0 | 4 |
| r027 | room | 3 | `d.285` | death | 6 | 6 | 35 |
| r028 | room | 4 | `d.480` | success | 4 | 8 | 26 |
| r029 | room | 5 | `d.525` | success | 0 | 0 | 21 |
| r030 | boss | 6 | `s.boss.5130` | death | 4 | 8 | 170 |
| r031 | room | 1 | `d.200` | success | 0 | 0 | 4 |
| r032 | room | 2 | `d.368` | success | 0 | 0 | 11 |
| r033 | room | 3 | `d.150` | success | 0 | 0 | 12 |
| r034 | room | 4 | `d.460` | success | 3 | 3 | 20 |
| r035 | boss | 5 | `x.boss.0` | death | 4 | 8 | 42 |
| r036 | room | 6 | `d.3` | success | 1 | 2 | 11 |
| r037 | room | 1 | `d.80` | success | 0 | 0 | 6 |
| r038 | room | 2 | `d.658` | success | 0 | 0 | 30 |
| r039 | room | 3 | `d.59` | success | 1 | 1 | 8 |
| r040 | boss | 4 | `s.boss.6000` | death | 3 | 6 | 43 |
| r041 | room | 5 | `d.7` | success | 3 | 6 | 7 |
| r042 | room | 6 | `d.91` | success | 0 | 0 | 19 |
| r043 | room | 1 | `d.310` | success | 0 | 0 | 6 |
| r044 | room | 2 | `d.1096` | success | 0 | 0 | 3 |
| r045 | boss | 3 | `s.boss.1116` | success | 3 | 3 | 46 |
| r046 | room | 4 | `d.550` | success | 1 | 2 | 62 |
| r047 | room | 5 | `d.572` | success | 1 | 2 | 10 |
| r048 | room | 6 | `d.14` | success | 7 | 14 | 39 |
| r049 | room | 1 | `d.569` | success | 0 | 0 | 8 |
| r050 | boss | 2 | `s.boss.1066` | success | 0 | 0 | 93 |
| r051 | room | 3 | `d.565` | success | 6 | 6 | 14 |
| r052 | room | 4 | `d.954` | success | 2 | 2 | 9 |
| r053 | room | 5 | `d.464` | success | 1 | 2 | 34 |
| r054 | room | 6 | `d.98` | success | 1 | 2 | 15 |
| r055 | boss | 1 | `s.boss.5194` | death | 6 | 6 | 108 |
| r056 | room | 2 | `d.548` | success | 1 | 1 | 18 |
| r057 | room | 3 | `d.400` | success | 0 | 0 | 10 |
| r058 | room | 4 | `d.1020` | success | 1 | 2 | 16 |
| r059 | room | 5 | `d.103` | success | 0 | 0 | 10 |
| r060 | boss | 6 | `s.boss.3391` | success | 4 | 8 | 37 |
