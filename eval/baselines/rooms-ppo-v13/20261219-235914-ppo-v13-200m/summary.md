# Room eval: rooms (bot)

- commit `bf3c584+dirty`, schema v6
- fighter (low level, when the bot plays): ppo-v13-200m
- challenges played: 50/50
- cleared: **46/49** (normal 37/39, boss 9/10)
- depth 1: 16/16, hits per room 0.94
- depth 2: 16/17, hits per room 1.24
- depth 3: 14/16, hits per room 1.50
- outcomes: death 1, empty 1, success 46, timeout 2
- not scored: empty (no enemies), setup_failed, retried
- goto variant mismatches: 0

| id | kind | depth | room | outcome | hits | half hearts lost | time (s) |
|---|---|---|---|---|---|---|---|
| r001 | room | 2 | `d.1027` | success | 1 | 1 | 11 |
| r002 | room | 1 | `d.373` | success | 0 | 0 | 18 |
| r003 | room | 1 | `d.892` | success | 0 | 0 | 9 |
| r004 | room | 2 | `d.925` | success | 0 | 0 | 9 |
| r005 | boss | 1 | `s.boss.2070` | success | 0 | 0 | 15 |
| r006 | room | 2 | `d.892` | success | 0 | 0 | 15 |
| r007 | room | 1 | `d.312` | success | 0 | 0 | 5 |
| r008 | room | 3 | `d.961` | success | 0 | 0 | 4 |
| r009 | room | 2 | `d.757` | success | 1 | 2 | 26 |
| r010 | boss | 3 | `s.boss.2030` | success | 1 | 1 | 44 |
| r011 | room | 1 | `d.78` | success | 0 | 0 | 2 |
| r012 | room | 2 | `d.593` | success | 2 | 3 | 6 |
| r013 | room | 3 | `d.42` | success | 0 | 0 | 10 |
| r014 | room | 3 | `d.966` | success | 2 | 2 | 9 |
| r015 | boss | 1 | `s.boss.1037` | success | 4 | 4 | 34 |
| r016 | room | 2 | `d.355` | success | 4 | 4 | 12 |
| r017 | room | 2 | `d.117` | timeout | 2 | 2 | 120 |
| r018 | room | 3 | `d.916` | success | 1 | 1 | 5 |
| r019 | room | 3 | `d.321` | success | 2 | 2 | 35 |
| r020 | boss | 1 | `s.boss.1118` | success | 3 | 3 | 43 |
| r021 | room | 3 | `d.402` | success | 3 | 4 | 36 |
| r022 | room | 3 | `d.736` | timeout | 2 | 2 | 120 |
| r023 | room | 3 | `d.572` | success | 0 | 0 | 4 |
| r024 | room | 3 | `d.42` | success | 2 | 2 | 14 |
| r025 | boss | 1 | `s.boss.4013` | success | 2 | 4 | 26 |
| r026 | room | 3 | `d.996` | success | 2 | 2 | 31 |
| r027 | room | 3 | `d.1095` | success | 1 | 2 | 23 |
| r028 | room | 1 | `d.1017` | success | 0 | 0 | 6 |
| r029 | room | 2 | `d.749` | success | 2 | 3 | 107 |
| r030 | boss | 1 | `s.boss.5162` | success | 2 | 2 | 42 |
| r031 | room | 1 | `d.1144` | success | 0 | 0 | 10 |
| r032 | room | 2 | `d.997` | success | 0 | 0 | 16 |
| r033 | room | 3 | `d.971` | success | 1 | 1 | 16 |
| r034 | room | 2 | `d.825` | success | 1 | 1 | 11 |
| r035 | boss | 3 | `s.boss.5250` | death | 5 | 6 | 147 |
| r036 | room | 3 | `d.965` | success | 1 | 1 | 10 |
| r037 | room | 1 | `d.800` | success | 0 | 0 | 20 |
| r038 | room | 3 | `d.501` | success | 1 | 1 | 9 |
| r039 | room | 2 | `d.514` | success | 0 | 0 | 14 |
| r040 | boss | 1 | `s.boss.2053` | success | 3 | 3 | 47 |
| r041 | room | 1 | `d.342` | empty | 0 | 0 | 0 |
| r042 | room | 2 | `d.997` | success | 1 | 1 | 18 |
| r043 | room | 2 | `d.955` | success | 3 | 3 | 29 |
| r044 | room | 1 | `d.161` | success | 0 | 0 | 5 |
| r045 | boss | 2 | `s.boss.2060` | success | 4 | 4 | 20 |
| r046 | room | 2 | `d.998` | success | 0 | 0 | 42 |
| r047 | room | 1 | `d.896` | success | 0 | 0 | 9 |
| r048 | room | 1 | `d.998` | success | 1 | 2 | 11 |
| r049 | room | 2 | `d.919` | success | 0 | 0 | 4 |
| r050 | boss | 2 | `s.boss.4021` | success | 0 | 0 | 21 |
