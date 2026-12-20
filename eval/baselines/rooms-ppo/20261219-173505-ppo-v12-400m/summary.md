# Room eval: rooms (bot)

- commit `9173f8a`, schema v6
- fighter (low level, when the bot plays): ppo-v12-400m
- challenges played: 50/50
- cleared: **39/49** (normal 34/39, boss 5/10)
- depth 1: 14/16, hits per room 1.25
- depth 2: 13/17, hits per room 1.35
- depth 3: 12/16, hits per room 1.75
- outcomes: death 8, empty 1, success 39, timeout 2
- not scored: empty (no enemies), setup_failed, retried
- goto variant mismatches: 0

| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |
|---|---|---|---|---|---|---|---|
| r001 | room | 2 | `d.1027` | success | 1 | 1 | 10 |
| r002 | room | 1 | `d.373` | success | 0 | 0 | 20 |
| r003 | room | 1 | `d.892` | success | 0 | 0 | 15 |
| r004 | room | 2 | `d.925` | success | 0 | 0 | 10 |
| r005 | boss | 1 | `s.boss.2070` | success | 0 | 0 | 16 |
| r006 | room | 2 | `d.892` | success | 0 | 0 | 16 |
| r007 | room | 1 | `d.312` | success | 0 | 0 | 6 |
| r008 | room | 3 | `d.961` | success | 0 | 0 | 4 |
| r009 | room | 2 | `d.757` | success | 2 | 2 | 22 |
| r010 | boss | 3 | `s.boss.2030` | death | 6 | 6 | 67 |
| r011 | room | 1 | `d.78` | success | 2 | 2 | 78 |
| r012 | room | 2 | `d.593` | success | 2 | 3 | 9 |
| r013 | room | 3 | `d.42` | success | 0 | 0 | 10 |
| r014 | room | 3 | `d.966` | success | 1 | 1 | 8 |
| r015 | boss | 1 | `s.boss.1037` | success | 4 | 4 | 27 |
| r016 | room | 2 | `d.355` | death | 5 | 6 | 18 |
| r017 | room | 2 | `d.117` | timeout | 0 | 0 | 120 |
| r018 | room | 3 | `d.916` | success | 0 | 0 | 5 |
| r019 | room | 3 | `d.321` | success | 1 | 1 | 65 |
| r020 | boss | 1 | `s.boss.1118` | death | 6 | 6 | 25 |
| r021 | room | 3 | `d.402` | death | 4 | 6 | 47 |
| r022 | room | 3 | `d.736` | success | 1 | 1 | 93 |
| r023 | room | 3 | `d.572` | success | 0 | 0 | 10 |
| r024 | room | 3 | `d.42` | success | 0 | 0 | 6 |
| r025 | boss | 1 | `s.boss.4013` | death | 3 | 6 | 22 |
| r026 | room | 3 | `d.996` | death | 6 | 6 | 30 |
| r027 | room | 3 | `d.1095` | success | 1 | 2 | 21 |
| r028 | room | 1 | `d.1017` | success | 1 | 1 | 5 |
| r029 | room | 2 | `d.749` | timeout | 0 | 0 | 120 |
| r030 | boss | 1 | `s.boss.5162` | success | 2 | 2 | 48 |
| r031 | room | 1 | `d.1144` | success | 0 | 0 | 8 |
| r032 | room | 2 | `d.997` | success | 0 | 0 | 11 |
| r033 | room | 3 | `d.971` | success | 1 | 1 | 12 |
| r034 | room | 2 | `d.825` | success | 0 | 0 | 15 |
| r035 | boss | 3 | `s.boss.5250` | death | 5 | 6 | 79 |
| r036 | room | 3 | `d.965` | success | 1 | 1 | 9 |
| r037 | room | 1 | `d.800` | success | 0 | 0 | 37 |
| r038 | room | 3 | `d.501` | success | 1 | 1 | 16 |
| r039 | room | 2 | `d.514` | success | 1 | 1 | 12 |
| r040 | boss | 1 | `s.boss.2053` | success | 2 | 2 | 37 |
| r041 | room | 1 | `d.342` | empty | 0 | 0 | 0 |
| r042 | room | 2 | `d.997` | success | 1 | 1 | 12 |
| r043 | room | 2 | `d.955` | success | 2 | 2 | 28 |
| r044 | room | 1 | `d.161` | success | 0 | 0 | 6 |
| r045 | boss | 2 | `s.boss.2060` | success | 3 | 4 | 20 |
| r046 | room | 2 | `d.998` | success | 0 | 0 | 30 |
| r047 | room | 1 | `d.896` | success | 0 | 0 | 9 |
| r048 | room | 1 | `d.998` | success | 0 | 0 | 6 |
| r049 | room | 2 | `d.919` | success | 0 | 0 | 8 |
| r050 | boss | 2 | `s.boss.4021` | death | 6 | 6 | 17 |
