# Two names, one basket: who on this board is the same thing renamed

Session: 2026-12-08  |  window 2025-11-27 to 2026-12-08 (250 days)  |  gates: <= 20% of days move apart by > 0.50 pp AND the gap walks <= 1.0 pp

On this board's own prices, 736 pairs cannot be told apart for a year and do not walk apart; 566 of them are written under two different names. Those pairs gather into 22 families that span more than one name, and in 3 of them the dearest member carries more than 0.50 pp of extra premium over the cheapest -- on a 100,000 CNY ticket that is 2,439 CNY for nothing but picking the wrong name. A further 988 pairs move together day to day but walk apart over the year (a swap is a bet), and 149,801 do not move together at all.

| reading | value |
|---|---|
| board rows / live / with panel | 1589 / 610 / 604 |
| tickers in the screen | 551 (short history excluded: 53) |
| pairs screened | 1724 |
| SAME_BASKET / WALKS_APART / DAYS_APART | 736 / 988 / 149801 |
| accepted families (clique) / chains refused | 34 / 45 |
| families spanning more than one name | 22 |

## the line, measured on the board's own verdicts

Same-name pairs the prices accepted (r1804): n=316 -- this rule accepts 170 (54%) and refuses 146. Same-name pairs the prices refused: n=23 -- this rule accepts 0 and refuses 23. **KEEPS_THE_ACCEPTED_AND_REFUSES_EVERY_REFUSED_PAIR: of the 316 same-name pairs the prices accepted this rule accepts 170 (54%) and refuses 146; of the 23 pairs the prices refused it accepts none**

Which gate does the refusing: of the 146 accepted same-name pairs this rule refuses, **0 are refused by the day gate alone**, 143 by the year gate alone, 3 by both. The caveat below says the year gate costs recall; that line has to be read against this split.

**What the labelled negatives can and cannot police**: all 23 pairs the prices refused are refused by the year gate as well (day gate alone 1, year gate alone 0, both 22), and the least-drifted of them still sits at 0.3 pp -- so a drift line below that is not opposed by a single labelled negative on this board. Loosening 1.0 -> 3.0 recovers 287 same-name pairs and lets in 0 of them: this set polices the far side of the line, not the near side.

How far over the line the refusals sit (pp/yr of drift): 1.0-1.5: 42, 1.5-2.0: 44, 2.0-3.0: 31, 3.0+: 29.

Pairs the day gate let through and the year gate refused (drift descending) -- this is the "different dividends or fees make them drift" set, and the drift sizes are printed so the reader can judge the caveat rather than take it:

| a | b | drift pp/yr | share of days apart |
|---|---|---|---|
| 563300 | 562660 | 9.92 | 0.241 |
| 510760 | 510980 | 8.21 | 0.072 |
| 588460 | 588450 | 6.68 | 0.353 |
| 159995 | 516350 | 6.15 | 0.092 |
| 513520 | 159866 | 5.97 | 0.189 |
| 588040 | 588940 | 5.48 | 0.149 |
| 588060 | 588040 | 5.14 | 0.153 |
| 510880 | 515180 | 5.10 | 0.096 |
| 588150 | 588040 | 5.07 | 0.153 |
| 159995 | 512760 | 5.01 | 0.084 |

What moving the year line buys and what it also lets in (same labelled set, day gate held fixed):

| year line pp | accepted same-name pairs | price-refused pairs it would bless |
|---|---|---|
| 1.0 | 170 | 0 |
| 1.5 | 212 | 0 |
| 2.0 | 256 | 0 |
| 3.0 | 287 | 0 |

**The decision on the line is published, not left to each reader**: KEEP at 1.0 pp/yr -- no pair the board's own prices refused drifts less than 0.3 pp/yr, so the labelled set cannot place the line between 1.0 and there; the line is priced by what being wrong costs -- a swap made inside a 1.0 pp/yr band loses at most that band, while the 117 extra pairs a 3.0 pp line recovers each carry up to 3 pp/yr of drift. Cost: recall: 146 of the 316 same-name pairs the prices accepted are refused.

## what the year gate costs

The day gate is held fixed; only the drift line moves. Loosening it recovers same-basket pairs whose dividends differ and accepts swaps that are partly bets.

| drift line pp/yr | accepted pairs | across names | families | chains | over material | cost CNY |
|---|---|---|---|---|---|---|
| 0.5 | 388 | 299 | 28 | 26 | 5 | 6781 |
| 1.0 | 736 | 566 | 22 | 45 | 3 | 2439 |
| 2.0 | 1150 | 894 | 33 | 46 | 8 | 7261 |

## families a reader may switch inside

Families whose members are written under more than one name. Money is the dearest-vs-cheapest premium inside the family on a 100000 CNY ticket.

| names | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 日经225ETF, 日经ETF | 159866, 513000 | 159866 (1.40%) | 513000 (2.39%) | 0.99 | 993 |
| 中概互联, 互联中概 | 159605, 159607 | 159607 (1.28%) | 159605 (2.23%) | 0.94 | 945 |
| 港科ETF, 港科技30, 港科技TH | 159101, 159128, 159636 | 159128 (-1.19%) | 159636 (-0.69%) | 0.50 | 501 |
| 计算机, 计算机ETF | 159998, 512720 | 512720 (-0.09%) | 159998 (0.38%) | 0.47 | 468 |
| 恒生消费, 恒生消费ETF景顺 | 159699, 513970 | 159699 (-0.21%) | 513970 (0.13%) | 0.35 | 346 |
| 创业软件, 创软件 | 159107, 159256 | 159107 (-0.04%) | 159256 (0.15%) | 0.19 | 195 |
| 地产ETF, 地产龙头 | 159707, 159768 | 159707 (0.02%) | 159768 (0.14%) | 0.12 | 123 |
| 新能源, 新能源ETF | 159875, 516160 | 516160 (0.02%) | 159875 (0.14%) | 0.12 | 122 |
| 创新药, 创新药ETF | 159992, 515120 | 159992 (-0.20%) | 515120 (-0.12%) | 0.08 | 82 |
| 电信ETF, 通信ETF | 159507, 159695 | 159695 (-0.01%) | 159507 (0.07%) | 0.08 | 81 |
| 2000E, 中证2000ETF | 159532, 563300 | 159532 (0.04%) | 563300 (0.10%) | 0.06 | 65 |
| 中证红利ETF, 红利ETF | 515080, 515180 | 515080 (0.12%) | 515180 (0.18%) | 0.06 | 61 |
| 航天ETF, 航空航天 | 159227, 159267 | 159267 (0.19%) | 159227 (0.25%) | 0.05 | 53 |
| 深成ETF, 深证ETF | 159903, 159943 | 159903 (-0.07%) | 159943 (-0.03%) | 0.04 | 43 |
| 卫星ETF, 卫星产业 | 159218, 563530 | 159218 (0.05%) | 563530 (0.09%) | 0.03 | 34 |
| 医药, 医药ETF | 159929, 159938 | 159938 (-0.11%) | 159929 (-0.10%) | 0.01 | 12 |
| 电池ETF, 锂电池50 | 159755, 159840 | 159755 (0.03%) | 159840 (0.04%) | 0.01 | 7 |
| 信息安全ETF, 嘉实信安 | 159613, 562920 | 159613 (-0.24%) | 562920 (-0.24%) | 0.00 | 2 |
| 保证金, 华宝添益ETF, 货币ETF, 货币ETF建信 | 159001, 511620, 511660, 511700, 511990 | - | - | - | premium unobservable |
| 创业新能, 创新能源 | 159368, 159387 | - | - | - | premium unobservable |
| 稀有金属, 稀有金属ETF | 159608, 562800 | - | - | - | premium unobservable |
| 电池, 电池ETF | 159796, 561160 | - | - | - | premium unobservable |

Single-name accepted families (the label census's own ground, re-derived here with the two-gate ruler): 12.

## chains: pairs that agree pairwise but not all together (no money inside)

- 医药港股, 恒生生物, 恒生生物科技ETF, 恒生生科, 港生物, 港股医药 -- 159102, 159105, 159615, 159718, 159776, 159892, 513200, 513280 (9 members, 16 pairs not accepted)
- 化工ETF, 化工TH -- 159133, 159870, 516020, 516120 (4 members, 3 pairs not accepted)
- 现金流E, 现金流MW, 自由现金 -- 159201, 159222, 159223 (3 members, 1 pairs not accepted)
- 恒指互联, 恒生互联, 恒生互联网ETF -- 159202, 159688, 513330 (3 members, 1 pairs not accepted)
- 创业100, 创业ETF, 创业东财, 创业板, 创业板BS, 创业板EF -- 159205, 159908, 159915, 159948, 159952, 159957, 159971, 159977 (8 members, 14 pairs not accepted)
- 机器人, 机器人AI, 机器人ETF, 机器人NF, 机器人TF, 机器人业 -- 159213, 159258, 159526, 159551, 159770, 560770, 562500 (7 members, 9 pairs not accepted)
- HK创新药, 创新药E, 创新药HK, 创新药港, 港创新药, 港股创新药ETF -- 159217, 159286, 159297, 159316, 159567, 159570, 520690, 520880 (8 members, 18 pairs not accepted)
- 现金流ETF中银, 现金流NF, 现金流PA -- 159232, 159233, 563760 (3 members, 1 pairs not accepted)
- AI创业, AI创业板, 创AI, 创AI富国, 创业AI, 创业AIDC -- 159242, 159246, 159279, 159363, 159381, 159382, 159388 (7 members, 11 pairs not accepted)
- 港科技NF, 港股科技ETF, 港股科技ETF景顺, 港股通科技ETF, 港股通科技ETF海富通, 科技HK50 -- 159269, 159747, 159750, 513020, 513150, 513560, 513860, 513980 (9 members, 18 pairs not accepted)
- 机器人E, 机器人FG, 机器人PH, 机器人基 -- 159272, 159278, 159530, 159559 (4 members, 3 pairs not accepted)
- 300ETF, 300万家, 300基金, A50, A500, A500DC -- 159300, 159330, 159338, 159339, 159351, 159352, 159353, 159356 (38 members, 498 pairs not accepted)
- HS医疗, 恒生医疗ETF, 港股医疗 -- 159303, 159557, 513060 (3 members, 1 pairs not accepted)
- 100红利, 低波红利, 红利100, 红利低波, 红利低波100ETF景顺, 红利低波ETF -- 159307, 159525, 159547, 159549, 512890, 515100, 563020 (7 members, 12 pairs not accepted)
- 芯片50, 芯片ETF, 芯片产业, 芯片指数, 芯片龙头 -- 159310, 159560, 159599, 159665, 512760, 516350, 516640, 516920 (8 members, 20 pairs not accepted)
- 黄金产业, 黄金股, 黄金股ETF, 黄金股ETF永赢, 黄金股票 -- 159315, 159321, 159562, 517400, 517520 (5 members, 5 pairs not accepted)
- 半导体E, 半导体设备ETF, 半导材料, 半导设备 -- 159327, 159516, 159558, 560780, 562590 (5 members, 5 pairs not accepted)
- 创50E, 创50ETF, 创业五零, 创业板50 -- 159369, 159681, 159682, 159949 (4 members, 2 pairs not accepted)
- 纳100ETF, 纳指, 纳指100ETF, 纳指ETF, 纳指大成, 纳斯达克 -- 159513, 159632, 159659, 159696, 159941, 513100, 513110, 513300 (10 members, 27 pairs not accepted)
- 互联网, 港股互联, 港股互联网ETF, 港股通互联网ETF -- 159568, 159792, 513040, 513770, 520650 (5 members, 5 pairs not accepted)
- ... and 25 more in the JSON

## what this face does not say

- two gates, both on PRICE only: a pair that passes is one the prices cannot tell apart for a year minus event days -- it is not a statement about the holdings
- the line is calibrated on the board's own SAME-NAME families (r1804); applying it across names is an extrapolation, and the calibration block is republished each run
- distribution policy is invisible here: two same-basket tickers that pay different dividends drift in price and are refused by gate 2 (a false refusal, not a risk)
- the money line is the dearest-vs-cheapest premium INSIDE an accepted family on a 100000 CNY ticket; it is the price of picking the wrong name, not a return
- one session of premiums: the family membership rests on a year of closes, the money on one day's board
- the screen drops tickers that did not trade every day of the window (53 here); they are counted, never filled with zeros
