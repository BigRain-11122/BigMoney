# Two names, one basket: who on this board is the same thing renamed

Session: 2026-12-04  |  window 2025-11-25 to 2026-12-04 (250 days)  |  gates: <= 20% of days move apart by > 0.50 pp AND the gap walks <= 1.0 pp

On this board's own prices, 882 pairs cannot be told apart for a year and do not walk apart; 693 of them are written under two different names. Those pairs gather into 24 families that span more than one name, and in 5 of them the dearest member carries more than 0.50 pp of extra premium over the cheapest -- on a 100,000 CNY ticket that is 7,446 CNY for nothing but picking the wrong name. A further 1283 pairs move together day to day but walk apart over the year (a swap is a bet), and 179,338 do not move together at all.

| reading | value |
|---|---|
| board rows / live / with panel | 1669 / 671 / 663 |
| tickers in the screen | 603 (short history excluded: 60) |
| pairs screened | 2165 |
| SAME_BASKET / WALKS_APART / DAYS_APART | 882 / 1283 / 179338 |
| accepted families (clique) / chains refused | 40 / 43 |
| families spanning more than one name | 24 |

## the line, measured on the board's own verdicts

Same-name pairs the prices accepted (r1804): n=360 -- this rule accepts 189 (52%) and refuses 171. Same-name pairs the prices refused: n=31 -- this rule accepts 0 and refuses 31. **KEEPS_THE_ACCEPTED_AND_REFUSES_EVERY_REFUSED_PAIR: of the 360 same-name pairs the prices accepted this rule accepts 189 (52%) and refuses 171; of the 31 pairs the prices refused it accepts none**

Which gate does the refusing: of the 171 accepted same-name pairs this rule refuses, **0 are refused by the day gate alone**, 167 by the year gate alone, 4 by both. The caveat below says the year gate costs recall; that line has to be read against this split.

**What the labelled negatives can and cannot police**: all 31 pairs the prices refused are refused by the year gate as well (day gate alone 0, year gate alone 1, both 30), and the least-drifted of them still sits at 2.1 pp -- so a drift line below that is not opposed by a single labelled negative on this board. Loosening 1.0 -> 3.0 recovers 333 same-name pairs and lets in 0 of them: this set polices the far side of the line, not the near side.

How far over the line the refusals sit (pp/yr of drift): 1.0-1.5: 54, 1.5-2.0: 46, 2.0-3.0: 44, 3.0+: 27.

Pairs the day gate let through and the year gate refused (drift descending) -- this is the "different dividends or fees make them drift" set, and the drift sizes are printed so the reader can judge the caveat rather than take it:

| a | b | drift pp/yr | share of days apart |
|---|---|---|---|
| 563300 | 562660 | 10.15 | 0.245 |
| 510760 | 510980 | 8.13 | 0.072 |
| 588460 | 588450 | 7.53 | 0.357 |
| 513520 | 159866 | 6.13 | 0.189 |
| 588370 | 588450 | 6.09 | 0.289 |
| 510880 | 515180 | 5.59 | 0.096 |
| 159995 | 516350 | 5.51 | 0.092 |
| 588060 | 588040 | 5.45 | 0.153 |
| 588040 | 588940 | 5.28 | 0.149 |
| 588150 | 588040 | 5.21 | 0.153 |

What moving the year line buys and what it also lets in (same labelled set, day gate held fixed):

| year line pp | accepted same-name pairs | price-refused pairs it would bless |
|---|---|---|
| 1.0 | 189 | 0 |
| 1.5 | 243 | 0 |
| 2.0 | 289 | 0 |
| 3.0 | 333 | 0 |

**The decision on the line is published, not left to each reader**: KEEP at 1.0 pp/yr -- no pair the board's own prices refused drifts less than 2.1 pp/yr, so the labelled set cannot place the line between 1.0 and there; the line is priced by what being wrong costs -- a swap made inside a 1.0 pp/yr band loses at most that band, while the 144 extra pairs a 3.0 pp line recovers each carry up to 3 pp/yr of drift. Cost: recall: 171 of the 360 same-name pairs the prices accepted are refused.

## what the year gate costs

The day gate is held fixed; only the drift line moves. Loosening it recovers same-basket pairs whose dividends differ and accepts swaps that are partly bets.

| drift line pp/yr | accepted pairs | across names | families | chains | over material | cost CNY |
|---|---|---|---|---|---|---|
| 0.5 | 499 | 390 | 23 | 33 | 2 | 6627 |
| 1.0 | 882 | 693 | 24 | 43 | 5 | 7446 |
| 2.0 | 1407 | 1118 | 28 | 52 | 6 | 13759 |

## families a reader may switch inside

Families whose members are written under more than one name. Money is the dearest-vs-cheapest premium inside the family on a 100000 CNY ticket.

| names | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 稀有金属, 稀有金属ETF | 159608, 562800 | 159608 (-4.80%) | 562800 (0.02%) | 4.82 | 4818 |
| 国泰标普, 标普ETF | 159612, 159655 | 159655 (7.21%) | 159612 (7.99%) | 0.78 | 781 |
| 中概互联, 互联中概 | 159605, 159607 | 159607 (-1.75%) | 159605 (-0.99%) | 0.76 | 759 |
| 日经225ETF, 日经ETF | 159866, 513000 | 159866 (-0.22%) | 513000 (0.33%) | 0.55 | 548 |
| 恒生红利ETF, 港股红利 | 159545, 513950 | 513950 (-0.39%) | 159545 (0.15%) | 0.54 | 540 |
| 港科ETF, 港科技30, 港科技TH | 159101, 159128, 159636 | 159636 (-0.98%) | 159101 (-0.57%) | 0.41 | 411 |
| 新能源, 新能源ETF | 159875, 516160 | 516160 (-0.12%) | 159875 (0.28%) | 0.40 | 398 |
| 半导体ETF国联安, 半导体NF | 159325, 512480 | 512480 (-0.21%) | 159325 (0.09%) | 0.30 | 301 |
| 科创信息ETF, 科创信息ETF摩根 | 588100, 588770 | 588100 (0.03%) | 588770 (0.32%) | 0.29 | 295 |
| 化工ETF, 化工TH, 化工基金 | 159129, 159133, 516120 | 159133 (-0.23%) | 159129 (0.02%) | 0.26 | 257 |
| 创业软件, 创软件 | 159107, 159256 | 159256 (-0.31%) | 159107 (-0.12%) | 0.19 | 194 |
| 地产ETF, 地产龙头 | 159707, 159768 | 159707 (-0.30%) | 159768 (-0.13%) | 0.17 | 170 |
| 创新药, 创新药ETF | 159992, 515120 | 159992 (-0.30%) | 515120 (-0.14%) | 0.17 | 169 |
| 有色, 有色金属 | 159871, 159876 | 159876 (-0.11%) | 159871 (0.03%) | 0.14 | 142 |
| 港股央企红利ETF景顺, 港股通红利ETF | 520900, 520990 | 520900 (-0.96%) | 520990 (-0.82%) | 0.14 | 139 |
| 生物药, 生物药30 | 159839, 159859 | 159859 (-1.92%) | 159839 (-1.78%) | 0.13 | 134 |
| 信息安全ETF, 嘉实信安 | 159613, 562920 | 562920 (0.50%) | 159613 (0.60%) | 0.10 | 102 |
| 日经225ETF, 日经ETF | 513520, 513880 | 513520 (0.41%) | 513880 (0.50%) | 0.09 | 92 |
| 中证红利ETF, 红利ETF | 515080, 515180 | 515180 (-0.10%) | 515080 (-0.03%) | 0.07 | 71 |
| 深100ETF, 深100NF | 159212, 159901 | 159901 (-0.07%) | 159212 (-0.01%) | 0.06 | 64 |
| 卫星ETF, 卫星产业 | 159218, 563530 | 159218 (0.13%) | 563530 (0.18%) | 0.05 | 51 |
| 电池, 电池ETF | 159796, 561160 | 159796 (-0.16%) | 561160 (-0.13%) | 0.03 | 31 |
| 深成ETF, 深证ETF | 159903, 159943 | 159903 (0.02%) | 159943 (0.03%) | 0.00 | 2 |
| 保证金, 华宝添益ETF, 招商财富宝ETF, 添富快钱, 货币ETF, 货币ETF建信 | 159001, 159005, 511620, 511660, 511700, 511850, 511990 | - | - | - | premium unobservable |

Single-name accepted families (the label census's own ground, re-derived here with the two-gate ruler): 16.

## chains: pairs that agree pairwise but not all together (no money inside)

- 恒生生物, 恒生生物科技ETF, 恒生生科, 港生物, 港股创新药ETF, 港股创新药ETF景顺 -- 159102, 159105, 159615, 159718, 159892, 513120, 513200, 513280 (12 members, 44 pairs not accepted)
- 现金流E, 现金流基, 自由现金 -- 159201, 159221, 159222 (3 members, 1 pairs not accepted)
- 创业100, 创业ETF, 创业东财, 创业板, 创业板BS, 创业板EF -- 159205, 159908, 159915, 159948, 159952, 159957, 159964, 159971 (9 members, 19 pairs not accepted)
- 机器人, 机器人AI, 机器人ETF, 机器人NF, 机器人TF, 机器人业 -- 159213, 159258, 159526, 159551, 159770, 560770, 562500 (7 members, 9 pairs not accepted)
- 创新药E, 创新药HK, 创新药港, 港创新药, 港股新药, 港股通创新药ETF -- 159217, 159286, 159297, 159316, 159570, 520880 (6 members, 8 pairs not accepted)
- 现金流ETF, 现金流ETF中银, 现金流NF, 现金流PA -- 159232, 159233, 563390, 563760 (4 members, 1 pairs not accepted)
- AI创业, AI创业板, 创AI, 创AI富国, 创业AI, 创业AIDC -- 159242, 159246, 159279, 159363, 159381, 159382, 159388 (7 members, 10 pairs not accepted)
- 港科技NF, 港股科技ETF, 港股科技ETF景顺, 港股通科技ETF, 港股通科技ETF海富通, 科技HK50 -- 159269, 159747, 159750, 513020, 513150, 513560, 513860, 513980 (8 members, 15 pairs not accepted)
- 机器人E, 机器人FG, 机器人PH, 机器人基 -- 159272, 159278, 159530, 159559 (4 members, 2 pairs not accepted)
- 300ETF, 300万家, 300基金, A50, A500, A500DC -- 159300, 159330, 159338, 159339, 159351, 159352, 159353, 159356 (47 members, 747 pairs not accepted)
- HS医疗, 恒生医疗ETF, 港股医疗 -- 159303, 159557, 513060 (3 members, 1 pairs not accepted)
- 芯片, 芯片50, 芯片ETF, 芯片产业, 芯片基金, 芯片指数 -- 159310, 159560, 159599, 159665, 159801, 159813, 159995, 512760 (11 members, 44 pairs not accepted)
- 黄金产业, 黄金股, 黄金股ETF, 黄金股ETF永赢 -- 159321, 159562, 517400, 517520 (4 members, 3 pairs not accepted)
- 半导体E, 半导体设备ETF, 半导材料, 半导设备 -- 159327, 159516, 159558, 560780, 562590 (5 members, 5 pairs not accepted)
- 500ETF, 500基金, 中证500ETF -- 159337, 159922, 510500, 510510, 510580, 512500 (6 members, 9 pairs not accepted)
- 创50E, 创50ETF, 创50指数, 创业五零, 创业板50 -- 159369, 159371, 159681, 159682, 159949 (5 members, 3 pairs not accepted)
- 纳100ETF, 纳指, 纳指100ETF, 纳指ETF, 纳指基金, 纳指大成 -- 159501, 159513, 159632, 159659, 159696, 159941, 513100, 513110 (11 members, 33 pairs not accepted)
- 低波红利, 红利低波, 红利低波100ETF景顺, 红利低波ETF -- 159525, 159547, 512890, 515100, 563020 (5 members, 5 pairs not accepted)
- 互联网, 港股互联, 港股互联网ETF, 港股通互联网ETF -- 159568, 159792, 513770, 520650 (4 members, 3 pairs not accepted)
- 软件50, 软件ETF, 软件龙头 -- 159590, 159852, 159899, 515230, 562930 (5 members, 5 pairs not accepted)
- ... and 23 more in the JSON

## what this face does not say

- two gates, both on PRICE only: a pair that passes is one the prices cannot tell apart for a year minus event days -- it is not a statement about the holdings
- the line is calibrated on the board's own SAME-NAME families (r1804); applying it across names is an extrapolation, and the calibration block is republished each run
- distribution policy is invisible here: two same-basket tickers that pay different dividends drift in price and are refused by gate 2 (a false refusal, not a risk)
- the money line is the dearest-vs-cheapest premium INSIDE an accepted family on a 100000 CNY ticket; it is the price of picking the wrong name, not a return
- one session of premiums: the family membership rests on a year of closes, the money on one day's board
- the screen drops tickers that did not trade every day of the window (60 here); they are counted, never filled with zeros
