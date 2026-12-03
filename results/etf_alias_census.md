# Two names, one basket: who on this board is the same thing renamed

Session: 2026-12-02  |  window 2025-11-21 to 2026-12-02 (250 days)  |  gates: <= 20% of days move apart by > 0.50 pp AND the gap walks <= 1.0 pp

On this board's own prices, 777 pairs cannot be told apart for a year and do not walk apart; 607 of them are written under two different names. Those pairs gather into 23 families that span more than one name, and in 2 of them the dearest member carries more than 0.50 pp of extra premium over the cheapest -- on a 100,000 CNY ticket that is 1,722 CNY for nothing but picking the wrong name. A further 1117 pairs move together day to day but walk apart over the year (a swap is a bet), and 163,706 do not move together at all.

| reading | value |
|---|---|
| board rows / live / with panel | 1669 / 638 / 631 |
| tickers in the screen | 576 (short history excluded: 55) |
| pairs screened | 1894 |
| SAME_BASKET / WALKS_APART / DAYS_APART | 777 / 1117 / 163706 |
| accepted families (clique) / chains refused | 36 / 43 |
| families spanning more than one name | 23 |

## the line, measured on the board's own verdicts

Same-name pairs the prices accepted (r1804): n=340 -- this rule accepts 170 (50%) and refuses 170. Same-name pairs the prices refused: n=26 -- this rule accepts 0 and refuses 26. **KEEPS_THE_ACCEPTED_AND_REFUSES_EVERY_REFUSED_PAIR: of the 340 same-name pairs the prices accepted this rule accepts 170 (50%) and refuses 170; of the 26 pairs the prices refused it accepts none**

Which gate does the refusing: of the 170 accepted same-name pairs this rule refuses, **0 are refused by the day gate alone**, 166 by the year gate alone, 4 by both. The caveat below says the year gate costs recall; that line has to be read against this split.

**What the labelled negatives can and cannot police**: all 26 pairs the prices refused are refused by the year gate as well (day gate alone 1, year gate alone 1, both 24), and the least-drifted of them still sits at 0.1 pp -- so a drift line below that is not opposed by a single labelled negative on this board. Loosening 1.0 -> 3.0 recovers 311 same-name pairs and lets in 0 of them: this set polices the far side of the line, not the near side.

How far over the line the refusals sit (pp/yr of drift): 1.0-1.5: 53, 1.5-2.0: 52, 2.0-3.0: 36, 3.0+: 29.

Pairs the day gate let through and the year gate refused (drift descending) -- this is the "different dividends or fees make them drift" set, and the drift sizes are printed so the reader can judge the caveat rather than take it:

| a | b | drift pp/yr | share of days apart |
|---|---|---|---|
| 563300 | 562660 | 9.66 | 0.245 |
| 510760 | 510980 | 8.68 | 0.072 |
| 588460 | 588450 | 6.81 | 0.357 |
| 588370 | 588450 | 6.15 | 0.285 |
| 159995 | 516350 | 5.98 | 0.092 |
| 588040 | 588940 | 5.53 | 0.149 |
| 588060 | 588040 | 5.47 | 0.153 |
| 588150 | 588040 | 5.36 | 0.153 |
| 588370 | 588460 | 5.18 | 0.414 |
| 589080 | 589600 | 5.15 | 0.084 |

What moving the year line buys and what it also lets in (same labelled set, day gate held fixed):

| year line pp | accepted same-name pairs | price-refused pairs it would bless |
|---|---|---|
| 1.0 | 170 | 0 |
| 1.5 | 223 | 0 |
| 2.0 | 275 | 0 |
| 3.0 | 311 | 0 |

**The decision on the line is published, not left to each reader**: KEEP at 1.0 pp/yr -- no pair the board's own prices refused drifts less than 0.1 pp/yr, so the labelled set cannot place the line between 1.0 and there; the line is priced by what being wrong costs -- a swap made inside a 1.0 pp/yr band loses at most that band, while the 141 extra pairs a 3.0 pp line recovers each carry up to 3 pp/yr of drift. Cost: recall: 170 of the 340 same-name pairs the prices accepted are refused.

## what the year gate costs

The day gate is held fixed; only the drift line moves. Loosening it recovers same-basket pairs whose dividends differ and accepts swaps that are partly bets.

| drift line pp/yr | accepted pairs | across names | families | chains | over material | cost CNY |
|---|---|---|---|---|---|---|
| 0.5 | 449 | 351 | 23 | 32 | 1 | 2170 |
| 1.0 | 778 | 608 | 23 | 43 | 2 | 1722 |
| 2.0 | 1241 | 966 | 32 | 44 | 5 | 7376 |

## families a reader may switch inside

Families whose members are written under more than one name. Money is the dearest-vs-cheapest premium inside the family on a 100000 CNY ticket.

| names | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 2000E, 中证2000ETF | 159532, 563300 | 159532 (0.23%) | 563300 (1.40%) | 1.17 | 1166 |
| 创业软件, 创软件 | 159107, 159256 | 159107 (-0.03%) | 159256 (0.53%) | 0.56 | 556 |
| 港股科技ETF, 港股通科技ETF | 513160, 520980 | 520980 (-0.84%) | 513160 (-0.48%) | 0.36 | 358 |
| 中概互联, 互联中概 | 159605, 159607 | 159605 (-2.69%) | 159607 (-2.41%) | 0.28 | 283 |
| 稀有金属, 稀有金属ETF | 159608, 562800 | 562800 (-0.13%) | 159608 (0.11%) | 0.24 | 241 |
| 新能源, 新能源ETF | 159875, 516160 | 516160 (-0.08%) | 159875 (0.13%) | 0.22 | 218 |
| 深成ETF, 深证ETF | 159903, 159943 | 159903 (-0.17%) | 159943 (0.02%) | 0.19 | 186 |
| 港红利TH, 港股通央企红利ETF | 159281, 513910 | 159281 (-1.18%) | 513910 (-1.03%) | 0.16 | 157 |
| 中证红利ETF, 红利ETF | 515080, 515180 | 515180 (-0.04%) | 515080 (0.08%) | 0.11 | 114 |
| 地产ETF, 地产龙头 | 159707, 159768 | 159768 (-0.02%) | 159707 (0.09%) | 0.11 | 113 |
| 电池, 电池ETF | 159796, 561160 | 159796 (0.11%) | 561160 (0.22%) | 0.11 | 108 |
| 现金流E, 自由现金 | 159201, 159222 | 159201 (-0.10%) | 159222 (-0.02%) | 0.07 | 73 |
| 恒指互联, 恒生互联 | 159202, 159688 | 159688 (-0.66%) | 159202 (-0.59%) | 0.07 | 71 |
| 卫星ETF, 卫星产业 | 159218, 563530 | 159218 (0.01%) | 563530 (0.08%) | 0.07 | 67 |
| 航天航空, 航空TH | 159208, 159241 | 159241 (0.01%) | 159208 (0.08%) | 0.07 | 66 |
| 港创新药, 港股新药 | 159217, 159286 | 159286 (-1.21%) | 159217 (-1.14%) | 0.06 | 64 |
| 电网ETF, 电网设备 | 159320, 159326 | 159320 (-0.16%) | 159326 (-0.09%) | 0.06 | 63 |
| 软件50, 软件ETF | 159590, 515230 | 159590 (-0.07%) | 515230 (-0.02%) | 0.06 | 57 |
| 芯片, 芯片ETF | 159813, 159995 | 159995 (0.06%) | 159813 (0.12%) | 0.05 | 52 |
| XD上证50ETF, 上证180ETF, 上证50ETF | 510050, 510100, 510180 | 510100 (-0.02%) | 510050 (0.03%) | 0.04 | 45 |
| 港股消费, 港股通消费ETF | 159735, 513230 | 513230 (-1.00%) | 159735 (-0.97%) | 0.03 | 32 |
| 日经225ETF, 日经ETF | 159866, 513880 | 159866 (1.42%) | 513880 (1.43%) | 0.02 | 15 |
| 保证金, 华宝添益ETF, 招商财富宝ETF, 货币ETF, 货币ETF建信 | 159001, 511620, 511660, 511700, 511850, 511990 | - | - | - | premium unobservable |

Single-name accepted families (the label census's own ground, re-derived here with the two-gate ruler): 13.

## chains: pairs that agree pairwise but not all together (no money inside)

- 港科ETF, 港科技30, 港科技TH -- 159101, 159128, 159636 (3 members, 1 pairs not accepted)
- 恒生生物, 恒生生物科技ETF, 恒生生科, 港生物, 港股医药, 港股通医药ETF -- 159102, 159105, 159615, 159718, 159892, 513200, 513280, 513700 (8 members, 10 pairs not accepted)
- 创50E, 创50ETF, 创50指数, 创业100, 创业ETF, 创业东财 -- 159205, 159369, 159371, 159681, 159682, 159908, 159915, 159948 (13 members, 57 pairs not accepted)
- 机器人, 机器人AI, 机器人ETF, 机器人NF, 机器人TF -- 159213, 159258, 159526, 159770, 560770, 562500 (6 members, 7 pairs not accepted)
- 现金流DC, 现金流ETF, 现金流ETF中银, 现金流NF, 现金流PA -- 159232, 159233, 159235, 563390, 563760 (5 members, 2 pairs not accepted)
- AI创业, AI创业板, 创AI, 创AI富国, 创业AI, 创业AIDC -- 159242, 159246, 159279, 159363, 159381, 159382, 159388 (7 members, 7 pairs not accepted)
- 港科技NF, 港股科技ETF, 港股科技ETF景顺, 港股通科技ETF海富通, 科技HK50, 香港科技 -- 159269, 159747, 159750, 513020, 513560, 513860, 513980 (7 members, 13 pairs not accepted)
- 机器人E, 机器人FG, 机器人PH, 机器人基 -- 159272, 159278, 159530, 159559 (4 members, 3 pairs not accepted)
- HK创新药, 创新药E, 创新药HK, 创新药港, 港股创新药ETF, 港股通创新药ETF -- 159297, 159316, 159567, 159570, 520690, 520880 (6 members, 9 pairs not accepted)
- 300ETF, 300基金, A50, A500, A500DC, A500E -- 159300, 159330, 159338, 159339, 159351, 159352, 159353, 159356 (39 members, 477 pairs not accepted)
- HS医疗, 恒生医疗ETF, 港股医疗 -- 159303, 159557, 513060 (3 members, 1 pairs not accepted)
- 100红利, 低波红利, 红利100, 红利低波, 红利低波100ETF景顺, 红利低波ETF -- 159307, 159525, 159547, 159549, 512890, 515100, 563020 (7 members, 12 pairs not accepted)
- 芯片50, 芯片ETF, 芯片产业, 芯片指数, 芯片龙头 -- 159310, 159560, 159599, 159665, 512760, 516350, 516640, 516920 (8 members, 21 pairs not accepted)
- 黄金产业, 黄金股, 黄金股ETF, 黄金股ETF永赢 -- 159321, 159562, 517400, 517520 (4 members, 2 pairs not accepted)
- 半导体E, 半导体设备ETF, 半导材料, 半导设备 -- 159327, 159516, 159558, 560780, 562590 (5 members, 5 pairs not accepted)
- 纳100ETF, 纳指, 纳指100ETF, 纳指ETF, 纳指大成, 纳斯达克 -- 159513, 159632, 159659, 159696, 159941, 513100, 513110, 513300 (10 members, 26 pairs not accepted)
- 港股互联, 港股互联网ETF, 港股通互联网ETF -- 159568, 513770, 520650 (3 members, 1 pairs not accepted)
- 电力ETF, 绿电ETF, 绿色电力, 绿色电力ETF -- 159611, 159625, 561170, 561560, 562550, 562960 (6 members, 9 pairs not accepted)
- AH创新药, 创新药AH, 创新药ETF -- 159622, 159748, 517110 (3 members, 1 pairs not accepted)
- 1000ETF, ZZ1000, 中证1000, 中证1000ETF -- 159629, 159633, 159845, 512100, 516300, 560010, 560110 (7 members, 6 pairs not accepted)
- ... and 23 more in the JSON

## what this face does not say

- two gates, both on PRICE only: a pair that passes is one the prices cannot tell apart for a year minus event days -- it is not a statement about the holdings
- the line is calibrated on the board's own SAME-NAME families (r1804); applying it across names is an extrapolation, and the calibration block is republished each run
- distribution policy is invisible here: two same-basket tickers that pay different dividends drift in price and are refused by gate 2 (a false refusal, not a risk)
- the money line is the dearest-vs-cheapest premium INSIDE an accepted family on a 100000 CNY ticket; it is the price of picking the wrong name, not a return
- one session of premiums: the family membership rests on a year of closes, the money on one day's board
- the screen drops tickers that did not trade every day of the window (55 here); they are counted, never filled with zeros
