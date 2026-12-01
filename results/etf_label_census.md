# The board's own labels, adjudicated by its own prices

Session: 2026-12-01  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

53 of 1171 labels are written on two or more live tickers; the price history calls 43 of those one basket, 4 a family and 6 none at all. 47 groups of true substitutes survive the clique test and 6 carry a premium spread over 0.50 pp (8707 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1669 / 1171 |
| labels on >= 2 live tickers | 53 |
| pairs / priced pairs | 291 / 280 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 43 / 4 / 6 / 0 |
| groups of true substitutes (clique) | 47 |
| groups over the 0.50 pp line | 6 |
| their cost on a 100000 CNY swap | 8707 CNY |
| labels whose class rests on a subset of their pairs | 1 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 科创50ETF (55/66 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.522 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.414 |
| 卫星ETF | MIXED | 4 | 6 | 0.397 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.393 |
| 电池ETF | MIXED | 3 | 3 | 0.384 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.368 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.361 |
| 港股通央企红利ETF | NOT_A_BASKET | 2 | 1 | 0.358 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.336 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 513380 (-2.97%) | 520920 (-0.32%) | 2.65 | 2649 |
| 日经225ETF | 513000, 513880 | 513880 (0.79%) | 513000 (2.81%) | 2.02 | 2025 |
| 科创人工智能ETF | 588730, 588760, 588930, 589010 | 588930 (-1.61%) | 588760 (-0.15%) | 1.46 | 1458 |
| 芯片ETF | 159995, 512760, 516350, 516640, 516920 | 516920 (-1.28%) | 516350 (-0.07%) | 1.21 | 1212 |
| 日经ETF | 159866, 513520 | 159866 (2.75%) | 513520 (3.52%) | 0.77 | 768 |
| 银行ETF | 159887, 512800, 512820, 515020, 515290, 516310 | 515020 (-0.40%) | 515290 (0.19%) | 0.59 | 595 |

41 further groups are one basket but their premium spread is under the 0.50 pp materiality line (德国ETF, 电力ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 游戏ETF, 化工ETF, 黄金ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 红利ETF, A500ETF, 中证1000ETF, 有色金属ETF, 卫星ETF, 军工ETF, 红利低波ETF, 港股通互联网ETF, 港股通医药ETF, 港股通信息技术ETF, 港股通红利ETF, 创新药ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 中证2000ETF, 科创50ETF, 科创新材料ETF, 科创成长ETF, 科创100ETF, 科创芯片ETF, 科创200ETF, 科创创业ETF, 科创半导体设备ETF, 科创综指ETF, 科创芯片设计ETF, 科创创新药ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
