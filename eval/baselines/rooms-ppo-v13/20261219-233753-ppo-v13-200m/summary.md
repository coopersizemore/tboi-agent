# Room eval: rooms (bot)

- commit `bf3c584+dirty`, schema v6
- fighter (low level, when the bot plays): ppo-v13-200m
- challenges played: 50/50
- cleared: **44/49** (normal 36/39, boss 8/10)
- depth 1: 16/16, hits per room 0.62
- depth 2: 15/17, hits per room 1.35
- depth 3: 13/16, hits per room 1.69
- outcomes: death 4, empty 1, success 44, timeout 1
- not scored: empty (no enemies), setup_failed, retried
- goto variant mismatches: 0

| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |
|---|---|---|---|---|---|---|---|
| r001 | room | 2 | `d.1027` | success | 0 | 0 | 12 |
| r002 | room | 1 | `d.373` | success | 0 | 0 | 39 |
| r003 | room | 1 | `d.892` | success | 0 | 0 | 14 |
| r004 | room | 2 | `d.925` | success | 0 | 0 | 8 |
| r005 | boss | 1 | `s.boss.2070` | success | 0 | 0 | 16 |
| r006 | room | 2 | `d.892` | success | 0 | 0 | 23 |
| r007 | room | 1 | `d.312` | success | 0 | 0 | 5 |
| r008 | room | 3 | `d.961` | success | 0 | 0 | 5 |
| r009 | room | 2 | `d.757` | success | 0 | 0 | 21 |
| r010 | boss | 3 | `s.boss.2030` | success | 3 | 3 | 35 |
| r011 | room | 1 | `d.78` | success | 1 | 1 | 17 |
| r012 | room | 2 | `d.593` | success | 1 | 1 | 7 |
| r013 | room | 3 | `d.42` | success | 0 | 0 | 11 |
| r014 | room | 3 | `d.966` | success | 5 | 5 | 18 |
| r015 | boss | 1 | `s.boss.1037` | success | 2 | 2 | 41 |
| r016 | room | 2 | `d.355` | success | 5 | 5 | 28 |
| r017 | room | 2 | `d.117` | success | 3 | 4 | 21 |
| r018 | room | 3 | `d.916` | success | 0 | 0 | 7 |
| r019 | room | 3 | `d.321` | success | 0 | 0 | 36 |
| r020 | boss | 1 | `s.boss.1118` | success | 3 | 3 | 32 |
| r021 | room | 3 | `d.402` | success | 3 | 4 | 31 |
| r022 | room | 3 | `d.736` | timeout | 0 | 0 | 120 |
| r023 | room | 3 | `d.572` | success | 0 | 0 | 3 |
| r024 | room | 3 | `d.42` | success | 1 | 1 | 6 |
| r025 | boss | 1 | `s.boss.4013` | success | 2 | 4 | 25 |
| r026 | room | 3 | `d.996` | death | 6 | 6 | 24 |
| r027 | room | 3 | `d.1095` | success | 0 | 0 | 19 |
| r028 | room | 1 | `d.1017` | success | 0 | 0 | 5 |
| r029 | room | 2 | `d.749` | success | 2 | 2 | 109 |
| r030 | boss | 1 | `s.boss.5162` | success | 1 | 1 | 41 |
| r031 | room | 1 | `d.1144` | success | 0 | 0 | 7 |
| r032 | room | 2 | `d.997` | success | 0 | 0 | 15 |
| r033 | room | 3 | `d.971` | success | 2 | 3 | 12 |
| r034 | room | 2 | `d.825` | success | 0 | 0 | 10 |
| r035 | boss | 3 | `s.boss.5250` | death | 4 | 7 | 65 |
| r036 | room | 3 | `d.965` | success | 2 | 2 | 10 |
| r037 | room | 1 | `d.800` | success | 0 | 0 | 13 |
| r038 | room | 3 | `d.501` | success | 1 | 1 | 10 |
| r039 | room | 2 | `d.514` | success | 0 | 0 | 19 |
| r040 | boss | 1 | `s.boss.2053` | success | 1 | 1 | 55 |
| r041 | room | 1 | `d.342` | empty | 0 | 0 | 0 |
| r042 | room | 2 | `d.997` | success | 0 | 0 | 25 |
| r043 | room | 2 | `d.955` | death | 6 | 6 | 26 |
| r044 | room | 1 | `d.161` | success | 0 | 0 | 5 |
| r045 | boss | 2 | `s.boss.2060` | success | 0 | 0 | 19 |
| r046 | room | 2 | `d.998` | success | 0 | 0 | 16 |
| r047 | room | 1 | `d.896` | success | 0 | 0 | 9 |
| r048 | room | 1 | `d.998` | success | 0 | 0 | 8 |
| r049 | room | 2 | `d.919` | success | 0 | 0 | 4 |
| r050 | boss | 2 | `s.boss.4021` | death | 6 | 6 | 22 |
