# Room eval: rooms-wide (bot)

- suite `rooms-wide` (fingerprint `674bed975d`)
- commit `2c826b7`, schema v6
- fighter (low level, when the bot plays): ppo-v17-200m
- challenges played: 60/60
- cleared: **48/60** (normal 42/48, boss 6/12)
- depth 1: 10/10, hits per room 0.80
- depth 2: 9/10, hits per room 1.60
- depth 3: 8/10, hits per room 2.10
- depth 4: 7/10, hits per room 1.90
- depth 5: 8/10, hits per room 2.30
- depth 6: 6/10, hits per room 2.50
- outcomes: death 12, success 48
- not scored: empty (no enemies), setup_failed, retried
- goto variant mismatches: 0

| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |
|---|---|---|---|---|---|---|---|
| r001 | room | 1 | `d.939` | success | 0 | 0 | 3 |
| r002 | room | 2 | `d.546` | success | 0 | 0 | 13 |
| r003 | room | 3 | `d.994` | success | 1 | 1 | 16 |
| r004 | room | 4 | `d.260` | success | 1 | 2 | 4 |
| r005 | boss | 5 | `s.boss.3600` | death | 9 | 18 | 76 |
| r006 | room | 6 | `d.6` | death | 3 | 6 | 23 |
| r007 | room | 1 | `d.310` | success | 0 | 0 | 7 |
| r008 | room | 2 | `d.579` | success | 0 | 0 | 14 |
| r009 | room | 3 | `d.458` | death | 6 | 6 | 10 |
| r010 | boss | 4 | `s.boss.1092` | death | 4 | 8 | 16 |
| r011 | room | 5 | `d.247` | success | 1 | 2 | 10 |
| r012 | room | 6 | `d.72` | death | 3 | 6 | 46 |
| r013 | room | 1 | `d.656` | success | 3 | 3 | 4 |
| r014 | room | 2 | `d.181` | success | 2 | 2 | 10 |
| r015 | boss | 3 | `s.boss.1061` | success | 3 | 4 | 44 |
| r016 | room | 4 | `d.903` | success | 0 | 0 | 15 |
| r017 | room | 5 | `d.494` | success | 2 | 4 | 28 |
| r018 | room | 6 | `d.187` | success | 2 | 4 | 47 |
| r019 | room | 1 | `d.312` | success | 0 | 0 | 8 |
| r020 | boss | 2 | `s.boss.5271` | death | 4 | 7 | 22 |
| r021 | room | 3 | `d.997` | success | 0 | 0 | 19 |
| r022 | room | 4 | `d.906` | success | 1 | 2 | 21 |
| r023 | room | 5 | `d.495` | success | 3 | 6 | 13 |
| r024 | room | 6 | `d.32` | death | 5 | 10 | 27 |
| r025 | boss | 1 | `s.boss.5173` | success | 4 | 4 | 68 |
| r026 | room | 2 | `d.141` | success | 0 | 0 | 5 |
| r027 | room | 3 | `d.285` | death | 6 | 6 | 27 |
| r028 | room | 4 | `d.480` | death | 5 | 10 | 18 |
| r029 | room | 5 | `d.525` | success | 0 | 0 | 17 |
| r030 | boss | 6 | `s.boss.5130` | death | 4 | 8 | 103 |
| r031 | room | 1 | `d.200` | success | 0 | 0 | 4 |
| r032 | room | 2 | `d.368` | success | 3 | 3 | 14 |
| r033 | room | 3 | `d.150` | success | 0 | 0 | 14 |
| r034 | room | 4 | `d.460` | success | 2 | 2 | 27 |
| r035 | boss | 5 | `x.boss.0` | death | 4 | 8 | 31 |
| r036 | room | 6 | `d.3` | success | 0 | 0 | 13 |
| r037 | room | 1 | `d.80` | success | 0 | 0 | 5 |
| r038 | room | 2 | `d.658` | success | 3 | 3 | 39 |
| r039 | room | 3 | `d.59` | success | 0 | 0 | 3 |
| r040 | boss | 4 | `s.boss.6000` | death | 3 | 6 | 10 |
| r041 | room | 5 | `d.7` | success | 2 | 4 | 9 |
| r042 | room | 6 | `d.91` | success | 0 | 0 | 11 |
| r043 | room | 1 | `d.310` | success | 0 | 0 | 6 |
| r044 | room | 2 | `d.1096` | success | 0 | 0 | 4 |
| r045 | boss | 3 | `s.boss.1116` | success | 1 | 2 | 66 |
| r046 | room | 4 | `d.550` | success | 1 | 2 | 45 |
| r047 | room | 5 | `d.572` | success | 0 | 0 | 20 |
| r048 | room | 6 | `d.14` | success | 4 | 8 | 32 |
| r049 | room | 1 | `d.569` | success | 0 | 0 | 9 |
| r050 | boss | 2 | `s.boss.1066` | success | 3 | 3 | 72 |
| r051 | room | 3 | `d.565` | success | 4 | 4 | 9 |
| r052 | room | 4 | `d.954` | success | 2 | 2 | 14 |
| r053 | room | 5 | `d.464` | success | 2 | 4 | 54 |
| r054 | room | 6 | `d.98` | success | 1 | 2 | 17 |
| r055 | boss | 1 | `s.boss.5194` | success | 1 | 1 | 63 |
| r056 | room | 2 | `d.548` | success | 1 | 1 | 19 |
| r057 | room | 3 | `d.400` | success | 0 | 0 | 18 |
| r058 | room | 4 | `d.1020` | success | 0 | 0 | 7 |
| r059 | room | 5 | `d.103` | success | 0 | 0 | 5 |
| r060 | boss | 6 | `s.boss.3391` | success | 3 | 6 | 38 |
