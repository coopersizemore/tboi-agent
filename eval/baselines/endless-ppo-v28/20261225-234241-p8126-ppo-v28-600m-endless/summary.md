# Eval: endless

- commit `6e7e540`, schema v8
- fighter (low level): ppo-v28-600m
- strategy layer (bombs, items, shops, special rooms): on
- success (won): **2/75**
- won (the game's own ending; evals before 12-24 stopped at the big chest after Isaac or Satan and called that success): 2/75
- outcomes: chest_unopened 15, death 54, stuck 4, success 2
- hits per room: mean 0.12, p90 0.16
- hits by tier: {'mid': 314, 'low': 1624}

| seed | outcome | stage | rooms | hits | hits/room | stuck | door fails | time (s) |
|---|---|---|---|---|---|---|---|---|
| F3SL 87FM | death | 3 | 94 | 11 | 0.117 | 0 | 0 | 503.5 |
| 6VTC N723 | death | 10 | 426 | 31 | 0.073 | 0 | 0 | 2255.9 |
| FARS AC1Q | chest_unopened | 11 | 467 | 35 | 0.075 | 2 | 0 | 2783.2 |
| W2AV XT6R | death | 10 | 415 | 48 | 0.116 | 0 | 0 | 3286.2 |
| 9Z93 LQHW | death | 10 | 445 | 31 | 0.07 | 0 | 0 | 2317.5 |
| FBSZ V8MY | death | 7 | 386 | 42 | 0.109 | 0 | 1 | 2132.9 |
| LN3V XLSM | death | 2 | 65 | 10 | 0.154 | 0 | 0 | 414.7 |
| XWEQ TSTL | chest_unopened | 10 | 434 | 35 | 0.081 | 0 | 0 | 2474.0 |
| SW6T 9MKZ | chest_unopened | 11 | 398 | 35 | 0.088 | 2 | 3 | 2546.3 |
| VJZN KR6J | death | 5 | 223 | 14 | 0.063 | 0 | 0 | 1330.2 |
| 98CX QW0Y | death | 7 | 357 | 39 | 0.109 | 2 | 0 | 2067.3 |
| DQZD K0QW | death | 7 | 309 | 44 | 0.142 | 0 | 0 | 2027.2 |
| C916 TW6Z | death | 5 | 183 | 8 | 0.044 | 0 | 0 | 1369.9 |
| 099J G2XJ | death | 10 | 444 | 35 | 0.079 | 0 | 0 | 2433.6 |
| YVD9 12ZL | death | 8 | 394 | 22 | 0.056 | 0 | 0 | 2216.6 |
| LJJQ 8WC8 | death | 10 | 399 | 63 | 0.158 | 2 | 0 | 3178.1 |
| VWRV H3D4 | death | 4 | 166 | 15 | 0.09 | 0 | 0 | 935.2 |
| 1MG9 W6PV | chest_unopened | 11 | 442 | 35 | 0.079 | 0 | 0 | 2577.1 |
| Y796 7W6Q | death | 5 | 201 | 15 | 0.075 | 0 | 0 | 1321.2 |
| YXCS 8MV4 | death | 8 | 454 | 31 | 0.068 | 2 | 0 | 2386.9 |
| 80K2 79VR | chest_unopened | 10 | 451 | 50 | 0.111 | 3 | 0 | 2725.3 |
| 0RVA 3649 | death | 6 | 246 | 32 | 0.13 | 2 | 0 | 1576.2 |
| FCSK 6SLF | stuck | 4 | 174 | 8 | 0.046 | 0 | 0 | 1203.9 |
| CJDS PX03 | stuck | 5 | 304 | 14 | 0.046 | 0 | 0 | 1311.3 |
| 4PJL 8GPA | chest_unopened | 10 | 393 | 15 | 0.038 | 0 | 0 | 2082.6 |
| EH10 RRE0 | death | 4 | 105 | 7 | 0.067 | 0 | 0 | 794.0 |
| VCKP RB30 | success | 10 | 444 | 56 | 0.126 | 3 | 0 | 2306.6 |
| 2V93 M0WZ | death | 5 | 187 | 16 | 0.086 | 0 | 0 | 1294.5 |
| GVDB BKJQ | death | 7 | 296 | 31 | 0.105 | 0 | 0 | 1927.3 |
| MYZB QQQ1 | chest_unopened | 11 | 495 | 41 | 0.083 | 1 | 0 | 2754.2 |
| 0YF2 LYWN | death | 10 | 460 | 36 | 0.078 | 0 | 0 | 2505.9 |
| J8MC 9A32 | chest_unopened | 10 | 534 | 29 | 0.054 | 0 | 0 | 2287.4 |
| S2JX 61LR | death | 6 | 382 | 50 | 0.131 | 0 | 0 | 2550.9 |
| 2MES 9LX8 | death | 10 | 478 | 29 | 0.061 | 0 | 2 | 2657.9 |
| K3R8 ADV9 | death | 7 | 360 | 32 | 0.089 | 1 | 0 | 1788.8 |
| 4Y6B 37JT | death | 10 | 522 | 33 | 0.063 | 3 | 1 | 2421.2 |
| 8E0K HD2P | death | 3 | 133 | 11 | 0.083 | 0 | 0 | 715.8 |
| P1WR YZEZ | death | 7 | 352 | 17 | 0.048 | 0 | 0 | 1874.2 |
| AZ6A JQRN | death | 10 | 324 | 37 | 0.114 | 1 | 0 | 2228.2 |
| 3SC1 3EPH | stuck | 1 | 9 | 2 | 0.222 | 0 | 0 | 337.4 |
| LQRT YF2X | chest_unopened | 10 | 522 | 26 | 0.05 | 0 | 0 | 2569.1 |
| 9S9S 78MX | death | 10 | 465 | 35 | 0.075 | 1 | 0 | 2165.6 |
| 30QQ 6HWF | death | 6 | 340 | 21 | 0.062 | 1 | 0 | 1660.3 |
| TWH0 C4W6 | death | 8 | 360 | 32 | 0.089 | 1 | 1 | 2061.5 |
| 2N06 P83T | chest_unopened | 10 | 527 | 31 | 0.059 | 2 | 0 | 2483.7 |
| VJGW NYZ6 | death | 1 | 10 | 6 | 0.6 | 0 | 0 | 161.8 |
| H9L9 FEF4 | chest_unopened | 10 | 391 | 32 | 0.082 | 5 | 0 | 2198.3 |
| BM3M 4JCS | death | 7 | 374 | 23 | 0.061 | 1 | 0 | 1984.1 |
| YEEV G7GT | success | 11 | 600 | 64 | 0.107 | 0 | 0 | 3380.3 |
| VJ37 FTX9 | death | 3 | 84 | 5 | 0.06 | 0 | 0 | 465.9 |
| BB8W S17C | stuck | 6 | 299 | 29 | 0.097 | 1 | 0 | 2330.2 |
| NFBV DJT4 | death | 1 | 9 | 6 | 0.667 | 0 | 0 | 244.2 |
| 9VNY 3BB6 | death | 8 | 444 | 19 | 0.043 | 0 | 0 | 2227.0 |
| 7PWD 297Z | death | 10 | 483 | 32 | 0.066 | 0 | 0 | 2724.3 |
| FEWA V3E0 | death | 3 | 45 | 9 | 0.2 | 0 | 0 | 305.8 |
| JKN7 43NL | death | 3 | 79 | 12 | 0.152 | 0 | 0 | 633.6 |
| 0H4F 8EJ3 | death | 8 | 321 | 35 | 0.109 | 0 | 0 | 2108.0 |
| TVWE LYKJ | death | 3 | 109 | 10 | 0.092 | 0 | 0 | 687.6 |
| HJET Y8LA | chest_unopened | 11 | 612 | 44 | 0.072 | 2 | 0 | 2875.7 |
| 6BHG YKZ3 | death | 1 | 27 | 6 | 0.222 | 0 | 0 | 215.5 |
| NFDZ GS0P | death | 4 | 116 | 10 | 0.086 | 0 | 0 | 715.0 |
| YA4A X9MJ | death | 8 | 400 | 43 | 0.107 | 1 | 0 | 2039.9 |
| F7QA 0KKY | death | 10 | 392 | 51 | 0.13 | 0 | 0 | 2764.7 |
| 4NJ6 M7RX | chest_unopened | 11 | 401 | 27 | 0.067 | 2 | 2 | 2519.6 |
| 08FZ EXZ2 | chest_unopened | 10 | 411 | 29 | 0.071 | 0 | 0 | 2751.3 |
| RECM 8AXH | death | 3 | 68 | 13 | 0.191 | 0 | 0 | 433.5 |
| F4B1 VKG1 | death | 3 | 56 | 8 | 0.143 | 0 | 0 | 398.5 |
| 4BJN XGR9 | death | 7 | 323 | 30 | 0.093 | 0 | 0 | 2021.0 |
| HJDD P2FT | death | 4 | 95 | 5 | 0.053 | 0 | 0 | 675.6 |
| QQRR 7MY1 | death | 4 | 179 | 16 | 0.089 | 0 | 0 | 892.8 |
| WLRQ XG6Q | death | 1 | 7 | 6 | 0.857 | 0 | 0 | 64.8 |
| 0Z31 9W67 | death | 3 | 53 | 3 | 0.057 | 0 | 0 | 504.8 |
| V7G7 GGTM | death | 3 | 103 | 12 | 0.117 | 0 | 0 | 777.4 |
| 8SYK G08L | chest_unopened | 11 | 484 | 21 | 0.043 | 1 | 0 | 2498.0 |
| YJ7E Z4QA | death | 8 | 397 | 42 | 0.106 | 4 | 0 | 2299.0 |
