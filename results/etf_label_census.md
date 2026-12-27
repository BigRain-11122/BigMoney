# The board's own labels, adjudicated by its own prices

Session: 2026-12-25  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

74 of 1170 labels are written on two or more live tickers; the price history calls 61 of those one basket, 7 a family and 6 none at all. 67 groups of true substitutes survive the clique test and 10 carry a premium spread over 0.50 pp (19092 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1668 / 1170 |
| labels on >= 2 live tickers | 74 |
| pairs / priced pairs | 388 / 381 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 61 / 7 / 6 / 0 |
| groups of true substitutes (clique) | 67 |
| groups over the 0.50 pp line | 10 |
| their cost on a 100000 CNY swap | 19092 CNY |
| labels whose class rests on a subset of their pairs | 1 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 银行ETF (21/28 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.326 |
| 通信ETF | NOT_A_BASKET | 2 | 1 | 0.452 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.449 |
| 创新药ETF | MIXED | 3 | 3 | 0.435 |
| 卫星ETF | MIXED | 5 | 10 | 0.435 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.386 |
| 电池ETF | MIXED | 3 | 3 | 0.385 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.384 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.371 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.331 |
| 消费ETF | NOT_A_BASKET | 2 | 1 | 0.327 |
| 软件ETF | MIXED | 4 | 6 | 0.315 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (15.90%) | 513100 (20.57%) | 4.67 | 4666 |
| 科创芯片ETF | 588200, 588290, 588750, 588810, 588890, 588990, 589100, 589130, 589190 | 588290 (-3.11%) | 589100 (0.33%) | 3.44 | 3443 |
| 机器人ETF | 560770, 562360, 562500 | 562500 (-2.48%) | 560770 (0.13%) | 2.61 | 2610 |
| 科创50ETF | 588000, 588040, 588050, 588060, 588080, 588090, 588150, 588280, 588870, 588940, 589150, 589360 | 588060 (-2.21%) | 588150 (0.25%) | 2.46 | 2459 |
| 标普500ETF | 513500, 513650 | 513650 (9.50%) | 513500 (11.29%) | 1.78 | 1783 |
| 日经ETF | 159866, 513520 | 159866 (0.88%) | 513520 (2.59%) | 1.71 | 1710 |
| 港股通互联网ETF | 513040, 520650 | 520650 (-0.61%) | 513040 (0.13%) | 0.74 | 744 |
| 新能源车ETF | 515030, 515700 | 515700 (-0.50%) | 515030 (0.08%) | 0.58 | 578 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 520920 | 513380 (-0.92%) | 513130 (-0.36%) | 0.57 | 566 |
| 港股通央企红利ETF | 513910, 513920 | 513910 (-0.36%) | 513920 (0.17%) | 0.53 | 533 |

57 further groups are one basket but their premium spread is under the 0.50 pp materiality line (A500, 德国ETF, 电力ETF, 稀土ETF, 石化ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 影视ETF, 光伏ETF, 游戏ETF, 化工ETF, 银行ETF, 黄金ETF, 芯片ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 红利ETF, 货币ETF, A500ETF, 证券保险ETF, 中证1000ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 日经225ETF, 港股通红利ETF, 创新药ETF, 大数据ETF, 工程机械ETF, 金融科技ETF, 云计算ETF, 电网设备ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 中证2000ETF, 科创新材料ETF, 科创成长ETF, 科创100ETF, 科创医药ETF, 科创200ETF, 科创创业ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创新能源ETF, 科创综指ETF, 科创芯片设计ETF, 科创创新药ETF).

## chains that are not cliques (no money priced inside them)

- 软件ETF: 159852, 515230, 561010, 562930 -- A~B and B~C is not A~C; not every pair inside was accepted

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
