# Two names, one basket: who on this board is the same thing renamed

Session: 2026-12-09  |  window 2025-11-28 to 2026-12-09 (250 days)  |  gates: <= 20% of days move apart by > 0.50 pp AND the gap walks <= 1.0 pp

On this board's own prices, 615 pairs cannot be told apart for a year and do not walk apart; 464 of them are written under two different names. Those pairs gather into 18 families that span more than one name, and in 2 of them the dearest member carries more than 0.50 pp of extra premium over the cheapest -- on a 100,000 CNY ticket that is 1,048 CNY for nothing but picking the wrong name. A further 841 pairs move together day to day but walk apart over the year (a swap is a bet), and 118,839 do not move together at all.

| reading | value |
|---|---|
| board rows / live / with panel | 1509 / 540 / 536 |
| tickers in the screen | 491 (short history excluded: 45) |
| pairs screened | 1456 |
| SAME_BASKET / WALKS_APART / DAYS_APART | 615 / 841 / 118839 |
| accepted families (clique) / chains refused | 32 / 36 |
| families spanning more than one name | 18 |

## the line, measured on the board's own verdicts

Same-name pairs the prices accepted (r1804): n=283 -- this rule accepts 151 (53%) and refuses 132. Same-name pairs the prices refused: n=13 -- this rule accepts 0 and refuses 13. **KEEPS_THE_ACCEPTED_AND_REFUSES_EVERY_REFUSED_PAIR: of the 283 same-name pairs the prices accepted this rule accepts 151 (53%) and refuses 132; of the 13 pairs the prices refused it accepts none**

Which gate does the refusing: of the 132 accepted same-name pairs this rule refuses, **0 are refused by the day gate alone**, 130 by the year gate alone, 2 by both. The caveat below says the year gate costs recall; that line has to be read against this split.

**What the labelled negatives can and cannot police**: all 13 pairs the prices refused are refused by the year gate as well (day gate alone 0, year gate alone 0, both 13), and the least-drifted of them still sits at 2.9 pp -- so a drift line below that is not opposed by a single labelled negative on this board. Loosening 1.0 -> 3.0 recovers 260 same-name pairs and lets in 0 of them: this set polices the far side of the line, not the near side.

How far over the line the refusals sit (pp/yr of drift): 1.0-1.5: 40, 1.5-2.0: 39, 2.0-3.0: 30, 3.0+: 23.

Pairs the day gate let through and the year gate refused (drift descending) -- this is the "different dividends or fees make them drift" set, and the drift sizes are printed so the reader can judge the caveat rather than take it:

| a | b | drift pp/yr | share of days apart |
|---|---|---|---|
| 563300 | 562660 | 10.29 | 0.241 |
| 510760 | 510980 | 8.23 | 0.072 |
| 159995 | 516350 | 6.68 | 0.096 |
| 510880 | 515180 | 5.70 | 0.096 |
| 588460 | 588450 | 5.42 | 0.353 |
| 588040 | 588940 | 5.38 | 0.149 |
| 588060 | 588040 | 5.07 | 0.153 |
| 588150 | 588040 | 4.87 | 0.153 |
| 515260 | 159997 | 4.49 | 0.161 |
| 588160 | 589180 | 4.48 | 0.145 |

What moving the year line buys and what it also lets in (same labelled set, day gate held fixed):

| year line pp | accepted same-name pairs | price-refused pairs it would bless |
|---|---|---|
| 1.0 | 151 | 0 |
| 1.5 | 191 | 0 |
| 2.0 | 230 | 0 |
| 3.0 | 260 | 0 |

**The decision on the line is published, not left to each reader**: KEEP at 1.0 pp/yr -- no pair the board's own prices refused drifts less than 2.9 pp/yr, so the labelled set cannot place the line between 1.0 and there; the line is priced by what being wrong costs -- a swap made inside a 1.0 pp/yr band loses at most that band, while the 109 extra pairs a 3.0 pp line recovers each carry up to 3 pp/yr of drift. Cost: recall: 132 of the 283 same-name pairs the prices accepted are refused.

## what the year gate costs

The day gate is held fixed; only the drift line moves. Loosening it recovers same-basket pairs whose dividends differ and accepts swaps that are partly bets.

| drift line pp/yr | accepted pairs | across names | families | chains | over material | cost CNY |
|---|---|---|---|---|---|---|
| 0.5 | 340 | 258 | 26 | 22 | 1 | 2334 |
| 1.0 | 615 | 464 | 18 | 36 | 2 | 1048 |
| 2.0 | 986 | 756 | 34 | 33 | 8 | 8930 |

## families a reader may switch inside

Families whose members are written under more than one name. Money is the dearest-vs-cheapest premium inside the family on a 100000 CNY ticket.

| names | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 生物药, 生物药30 | 159839, 159859 | 159859 (-0.17%) | 159839 (0.36%) | 0.54 | 535 |
| 日经225ETF, 日经ETF | 159866, 513000 | 159866 (1.66%) | 513000 (2.17%) | 0.51 | 513 |
| 信息安全ETF, 嘉实信安 | 159613, 562920 | 562920 (0.08%) | 159613 (0.54%) | 0.47 | 466 |
| AH创新药, 创新药AH | 159622, 159748 | 159622 (-0.27%) | 159748 (0.06%) | 0.33 | 333 |
| 恒指互联, 恒生互联 | 159202, 159688 | 159202 (-0.84%) | 159688 (-0.64%) | 0.21 | 205 |
| 创业软件, 创软件 | 159107, 159256 | 159256 (0.03%) | 159107 (0.20%) | 0.17 | 168 |
| 地产ETF, 地产龙头 | 159707, 159768 | 159707 (-0.13%) | 159768 (0.00%) | 0.13 | 132 |
| 新能源, 新能源ETF | 159875, 516160 | 159875 (0.07%) | 516160 (0.18%) | 0.11 | 112 |
| 机器人E, 机器人PH | 159278, 159530 | 159278 (-0.07%) | 159530 (0.03%) | 0.10 | 98 |
| 深成ETF, 深证ETF | 159903, 159943 | 159903 (-0.06%) | 159943 (0.03%) | 0.09 | 86 |
| 稀有金属, 稀有金属ETF | 159608, 562800 | 562800 (-0.07%) | 159608 (-0.04%) | 0.04 | 36 |
| 现金流E, 自由现金 | 159201, 159222 | 159201 (-0.04%) | 159222 (0.00%) | 0.04 | 36 |
| 畜牧ETF, 畜牧养殖ETF | 159867, 516670 | 516670 (-0.22%) | 159867 (-0.18%) | 0.03 | 32 |
| 中证红利ETF, 红利ETF | 515080, 515180 | 515080 (-0.04%) | 515180 (-0.01%) | 0.03 | 31 |
| 卫星ETF, 卫星产业 | 159218, 563530 | 159218 (-0.07%) | 563530 (-0.05%) | 0.03 | 29 |
| 2000E, 中证2000ETF | 159532, 563300 | 159532 (-0.26%) | 563300 (-0.24%) | 0.03 | 25 |
| 保证金, 华宝添益ETF, 招商财富宝ETF, 货币ETF, 货币ETF建信 | 159001, 511660, 511700, 511850, 511990 | - | - | - | premium unobservable |
| 电池, 电池ETF | 159796, 561160 | - | - | - | premium unobservable |

Single-name accepted families (the label census's own ground, re-derived here with the two-gate ruler): 14.

## chains: pairs that agree pairwise but not all together (no money inside)

- 恒生生物, 恒生生物科技ETF, 恒生生科, 港生物, 港股医药, 港股通医药ETF -- 159102, 159105, 159615, 159718, 159892, 513200, 513280 (7 members, 9 pairs not accepted)
- 创业100, 创业ETF, 创业东财, 创业板, 创业板BS, 创业板EF -- 159205, 159908, 159915, 159948, 159952, 159957, 159971, 159977 (8 members, 16 pairs not accepted)
- 机器人, 机器人AI, 机器人ETF, 机器人NF, 机器人TF -- 159213, 159258, 159526, 159770, 560770, 562500 (6 members, 6 pairs not accepted)
- 现金流ETF中银, 现金流NF, 现金流PA -- 159232, 159233, 563760 (3 members, 1 pairs not accepted)
- AI创业板, 创AI, 创AI富国, 创业AI, 创业AIDC, 创业板AI -- 159242, 159246, 159363, 159381, 159382, 159388 (6 members, 6 pairs not accepted)
- 港科技NF, 港股科技ETF, 港股科技ETF景顺, 港股通科技ETF, 港股通科技ETF海富通, 香港科技ETF兴银 -- 159269, 513020, 513150, 513560, 513860, 513980 (6 members, 7 pairs not accepted)
- 300ETF, 300基金, A50, A500, A500DC, A500E -- 159300, 159330, 159338, 159339, 159351, 159352, 159353, 159356 (37 members, 456 pairs not accepted)
- 100红利, XD红利低波ETF, 低波红利, 红利100, 红利低波, 红利低波100ETF景顺 -- 159307, 159525, 159547, 159549, 512890, 515100, 563020 (7 members, 12 pairs not accepted)
- 黄金产业, 黄金股, 黄金股ETF, 黄金股ETF永赢 -- 159321, 159562, 517400, 517520 (4 members, 2 pairs not accepted)
- 创50E, 创50ETF, 创业五零, 创业板50 -- 159369, 159681, 159682, 159949 (4 members, 2 pairs not accepted)
- 纳100ETF, 纳指, 纳指ETF, 纳指大成, 纳斯达克 -- 159513, 159632, 159659, 159696, 159941, 513110 (6 members, 9 pairs not accepted)
- 半导体E, 半导体设备ETF, 半导设备 -- 159516, 159558, 560780, 562590 (4 members, 3 pairs not accepted)
- 互联网, 港股互联, 港股互联网ETF, 港股通互联网ETF -- 159568, 159792, 513770, 520650 (4 members, 1 pairs not accepted)
- 软件50, 软件ETF -- 159590, 159852, 515230 (3 members, 1 pairs not accepted)
- 芯片ETF, 芯片指数 -- 159599, 512760, 516350, 516640, 516920 (5 members, 6 pairs not accepted)
- 电力ETF, 绿色电力, 绿色电力ETF -- 159611, 159625, 561170, 561560 (4 members, 3 pairs not accepted)
- 1000ETF, 中证1000ETF -- 159629, 512100, 560010, 560110 (4 members, 1 pairs not accepted)
- 有色基金, 有色金属ETF, 矿业ETF -- 159652, 512400, 516650, 561330 (4 members, 2 pairs not accepted)
- 券商ETF, 证券30, 证券ETF, 龙头券商 -- 159692, 159841, 159842, 159993, 512000, 512570, 512880, 512900 (10 members, 17 pairs not accepted)
- 恒指科技, 恒生科技, 恒生科技ETF, 港股科技 -- 159740, 159741, 159742, 513010, 513130, 513180, 513260, 513380 (11 members, 16 pairs not accepted)
- ... and 16 more in the JSON

## what this face does not say

- two gates, both on PRICE only: a pair that passes is one the prices cannot tell apart for a year minus event days -- it is not a statement about the holdings
- the line is calibrated on the board's own SAME-NAME families (r1804); applying it across names is an extrapolation, and the calibration block is republished each run
- distribution policy is invisible here: two same-basket tickers that pay different dividends drift in price and are refused by gate 2 (a false refusal, not a risk)
- the money line is the dearest-vs-cheapest premium INSIDE an accepted family on a 100000 CNY ticket; it is the price of picking the wrong name, not a return
- one session of premiums: the family membership rests on a year of closes, the money on one day's board
- the screen drops tickers that did not trade every day of the window (45 here); they are counted, never filled with zeros
