# Two names, one basket: who on this board is the same thing renamed

Session: 2026-12-03  |  window 2025-11-24 to 2026-12-03 (250 days)  |  gates: <= 20% of days move apart by > 0.50 pp AND the gap walks <= 1.0 pp

On this board's own prices, 766 pairs cannot be told apart for a year and do not walk apart; 590 of them are written under two different names. Those pairs gather into 25 families that span more than one name, and in 3 of them the dearest member carries more than 0.50 pp of extra premium over the cheapest -- on a 100,000 CNY ticket that is 1,832 CNY for nothing but picking the wrong name. A further 1027 pairs move together day to day but walk apart over the year (a swap is a bet), and 148,085 do not move together at all.

| reading | value |
|---|---|
| board rows / live / with panel | 1669 / 600 / 595 |
| tickers in the screen | 548 (short history excluded: 47) |
| pairs screened | 1793 |
| SAME_BASKET / WALKS_APART / DAYS_APART | 766 / 1027 / 148085 |
| accepted families (clique) / chains refused | 39 / 41 |
| families spanning more than one name | 25 |

## the line, measured on the board's own verdicts

Same-name pairs the prices accepted (r1804): n=337 -- this rule accepts 176 (52%) and refuses 161. Same-name pairs the prices refused: n=26 -- this rule accepts 0 and refuses 26. **KEEPS_THE_ACCEPTED_AND_REFUSES_EVERY_REFUSED_PAIR: of the 337 same-name pairs the prices accepted this rule accepts 176 (52%) and refuses 161; of the 26 pairs the prices refused it accepts none**

Which gate does the refusing: of the 161 accepted same-name pairs this rule refuses, **0 are refused by the day gate alone**, 160 by the year gate alone, 1 by both. The caveat below says the year gate costs recall; that line has to be read against this split.

**What the labelled negatives can and cannot police**: all 26 pairs the prices refused are refused by the year gate as well (day gate alone 1, year gate alone 1, both 24), and the least-drifted of them still sits at 0.9 pp -- so a drift line below that is not opposed by a single labelled negative on this board. Loosening 1.0 -> 3.0 recovers 310 same-name pairs and lets in 0 of them: this set polices the far side of the line, not the near side.

How far over the line the refusals sit (pp/yr of drift): 1.0-1.5: 50, 1.5-2.0: 53, 2.0-3.0: 31, 3.0+: 27.

Pairs the day gate let through and the year gate refused (drift descending) -- this is the "different dividends or fees make them drift" set, and the drift sizes are printed so the reader can judge the caveat rather than take it:

| a | b | drift pp/yr | share of days apart |
|---|---|---|---|
| 563300 | 562660 | 10.14 | 0.245 |
| 510760 | 510980 | 8.45 | 0.072 |
| 159995 | 516350 | 6.05 | 0.092 |
| 588040 | 588940 | 5.99 | 0.149 |
| 588060 | 588040 | 5.60 | 0.153 |
| 588150 | 588040 | 5.18 | 0.153 |
| 513520 | 159866 | 5.11 | 0.189 |
| 513100 | 513110 | 4.94 | 0.173 |
| 588040 | 588080 | 4.42 | 0.124 |
| 159561 | 513030 | 4.31 | 0.173 |

What moving the year line buys and what it also lets in (same labelled set, day gate held fixed):

| year line pp | accepted same-name pairs | price-refused pairs it would bless |
|---|---|---|
| 1.0 | 176 | 0 |
| 1.5 | 226 | 0 |
| 2.0 | 279 | 0 |
| 3.0 | 310 | 0 |

**The decision on the line is published, not left to each reader**: KEEP at 1.0 pp/yr -- no pair the board's own prices refused drifts less than 0.9 pp/yr, so the labelled set cannot place the line between 1.0 and there; the line is priced by what being wrong costs -- a swap made inside a 1.0 pp/yr band loses at most that band, while the 134 extra pairs a 3.0 pp line recovers each carry up to 3 pp/yr of drift. Cost: recall: 161 of the 337 same-name pairs the prices accepted are refused.

## what the year gate costs

The day gate is held fixed; only the drift line moves. Loosening it recovers same-basket pairs whose dividends differ and accepts swaps that are partly bets.

| drift line pp/yr | accepted pairs | across names | families | chains | over material | cost CNY |
|---|---|---|---|---|---|---|
| 0.5 | 427 | 337 | 26 | 27 | 3 | 2059 |
| 1.0 | 766 | 590 | 25 | 41 | 3 | 1832 |
| 2.0 | 1220 | 941 | 31 | 43 | 6 | 5265 |

## families a reader may switch inside

Families whose members are written under more than one name. Money is the dearest-vs-cheapest premium inside the family on a 100000 CNY ticket.

| names | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 日经225ETF, 日经ETF | 159866, 513000 | 159866 (4.14%) | 513000 (4.92%) | 0.78 | 782 |
| 国泰标普, 标普ETF | 159612, 159655 | 159655 (9.82%) | 159612 (10.36%) | 0.54 | 544 |
| 恒生红利ETF, 港股红利 | 159545, 513950 | 513950 (-0.88%) | 159545 (-0.38%) | 0.51 | 506 |
| 航天ETF, 航空航天 | 159227, 159267 | 159267 (0.58%) | 159227 (1.04%) | 0.45 | 454 |
| 港股汽车, 港股通汽车ETF | 159323, 520600 | 520600 (-0.85%) | 159323 (-0.51%) | 0.33 | 334 |
| 地产ETF, 地产龙头 | 159707, 159768 | 159768 (-0.40%) | 159707 (-0.13%) | 0.26 | 264 |
| 生物药, 生物药30 | 159839, 159859 | 159859 (-0.25%) | 159839 (0.00%) | 0.25 | 254 |
| 稀有金属, 稀有金属ETF | 159608, 562800 | 159608 (-0.27%) | 562800 (-0.06%) | 0.22 | 216 |
| 医疗创新ETF, 医药ETF | 159929, 516820 | 159929 (-0.19%) | 516820 (0.03%) | 0.21 | 215 |
| 中概互联, 互联中概 | 159605, 159607 | 159605 (-1.58%) | 159607 (-1.37%) | 0.21 | 208 |
| 上证180ETF, 上证50ETF | 510050, 510100, 510180 | 510100 (-0.28%) | 510180 (-0.09%) | 0.18 | 184 |
| 创业软件, 创软件 | 159107, 159256 | 159107 (-0.13%) | 159256 (0.01%) | 0.14 | 143 |
| 港红利TH, 港股通红利ETF | 159281, 513820 | 513820 (-0.99%) | 159281 (-0.85%) | 0.14 | 138 |
| 信息安全ETF, 嘉实信安 | 159613, 562920 | 562920 (0.10%) | 159613 (0.22%) | 0.11 | 114 |
| 恒生消费ETF, 恒生消费ETF景顺 | 513970, 520620 | 513970 (-0.65%) | 520620 (-0.56%) | 0.09 | 94 |
| 电池, 电池ETF | 159796, 561160 | 561160 (-0.16%) | 159796 (-0.08%) | 0.08 | 85 |
| 深成ETF, 深证ETF | 159903, 159943 | 159903 (-0.14%) | 159943 (-0.06%) | 0.08 | 83 |
| 创新药, 创新药ETF | 159992, 515120 | 515120 (-0.15%) | 159992 (-0.08%) | 0.08 | 76 |
| 新能源, 新能源ETF | 159875, 516160 | 159875 (-0.09%) | 516160 (-0.02%) | 0.07 | 73 |
| 中证红利ETF, 红利ETF | 515080, 515180 | 515080 (-0.09%) | 515180 (-0.04%) | 0.05 | 54 |
| 软件50, 软件ETF | 159590, 515230 | 515230 (-0.26%) | 159590 (-0.21%) | 0.05 | 45 |
| 港股央企红利ETF景顺, 港股通红利ETF | 520900, 520990 | 520900 (-1.03%) | 520990 (-0.99%) | 0.04 | 41 |
| 卫星ETF, 卫星产业 | 159218, 563530 | 159218 (-0.04%) | 563530 (-0.01%) | 0.03 | 34 |
| 现金流E, 自由现金 | 159201, 159222 | 159222 (-0.31%) | 159201 (-0.29%) | 0.01 | 13 |
| 保证金, 华宝添益ETF, 招商财富宝ETF, 货币ETF, 货币ETF建信 | 159001, 511620, 511660, 511700, 511850, 511990 | - | - | - | premium unobservable |

Single-name accepted families (the label census's own ground, re-derived here with the two-gate ruler): 14.

## chains: pairs that agree pairwise but not all together (no money inside)

- 港科ETF, 港科技30, 港科技TH -- 159101, 159128, 159636 (3 members, 1 pairs not accepted)
- 恒生生物, 恒生生物科技ETF, 恒生生科, 港生物, 港股医药, 港股通医药ETF -- 159102, 159105, 159615, 159718, 159892, 513200, 513280, 513700 (8 members, 11 pairs not accepted)
- 创业100, 创业ETF, 创业东财, 创业板, 创业板BS, 创业板EF -- 159205, 159908, 159915, 159948, 159952, 159957, 159971, 159977 (8 members, 15 pairs not accepted)
- 机器人, 机器人AI, 机器人ETF, 机器人NF, 机器人TF -- 159213, 159258, 159526, 159770, 562500 (5 members, 3 pairs not accepted)
- HK创新药, 创新药E, 创新药HK, 创新药港, 港创新药, 港股新药 -- 159217, 159286, 159297, 159316, 159567, 159570, 520880 (7 members, 15 pairs not accepted)
- 现金流DC, 现金流ETF中银, 现金流NF -- 159232, 159235, 563760 (3 members, 1 pairs not accepted)
- AI创业, AI创业板, 创AI, 创AI富国, 创业AI, 创业AIDC -- 159242, 159246, 159279, 159363, 159381, 159382, 159388 (7 members, 10 pairs not accepted)
- 港科技NF, 港股科技ETF, 港股科技ETF景顺, 港股通科技ETF海富通, 科技HK50, 香港科技 -- 159269, 159747, 159750, 513020, 513560, 513860, 513980 (7 members, 12 pairs not accepted)
- 机器人E, 机器人FG, 机器人PH, 机器人基 -- 159272, 159278, 159530, 159559 (4 members, 3 pairs not accepted)
- 300ETF, 300基金, A50, A500, A500DC, A500E -- 159300, 159330, 159338, 159339, 159351, 159352, 159353, 159356 (42 members, 577 pairs not accepted)
- HS医疗, 恒生医疗ETF, 港股医疗 -- 159303, 159557, 513060 (3 members, 1 pairs not accepted)
- 100红利, 低波红利, 红利低波100ETF景顺, 红利低波ETF -- 159307, 159547, 512890, 515100, 563020 (5 members, 6 pairs not accepted)
- 黄金产业, 黄金股, 黄金股ETF, 黄金股ETF永赢 -- 159321, 159562, 517400, 517520 (4 members, 2 pairs not accepted)
- 半导体E, 半导体设备ETF, 半导材料, 半导设备 -- 159327, 159516, 159558, 560780, 562590 (5 members, 5 pairs not accepted)
- 创50E, 创50ETF, 创业五零, 创业板50 -- 159369, 159681, 159682, 159949 (4 members, 2 pairs not accepted)
- 纳100ETF, 纳指, 纳指100ETF, 纳指ETF, 纳指大成, 纳斯达克 -- 159513, 159632, 159659, 159696, 159941, 513100, 513110, 513300 (10 members, 29 pairs not accepted)
- 互联网, 港股互联, 港股互联网ETF, 港股通互联网ETF -- 159568, 159792, 513770, 520650 (4 members, 2 pairs not accepted)
- 芯片ETF, 芯片指数, 芯片龙头 -- 159599, 159665, 512760, 516350, 516640, 516920 (6 members, 9 pairs not accepted)
- 电力ETF, 绿色电力ETF -- 159611, 561170, 561560 (3 members, 1 pairs not accepted)
- AH创新药, 创新药AH, 创新药ETF -- 159622, 159748, 517110 (3 members, 1 pairs not accepted)
- ... and 21 more in the JSON

## what this face does not say

- two gates, both on PRICE only: a pair that passes is one the prices cannot tell apart for a year minus event days -- it is not a statement about the holdings
- the line is calibrated on the board's own SAME-NAME families (r1804); applying it across names is an extrapolation, and the calibration block is republished each run
- distribution policy is invisible here: two same-basket tickers that pay different dividends drift in price and are refused by gate 2 (a false refusal, not a risk)
- the money line is the dearest-vs-cheapest premium INSIDE an accepted family on a 100000 CNY ticket; it is the price of picking the wrong name, not a return
- one session of premiums: the family membership rests on a year of closes, the money on one day's board
- the screen drops tickers that did not trade every day of the window (47 here); they are counted, never filled with zeros
