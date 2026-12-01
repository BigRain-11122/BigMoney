# The board's own labels, adjudicated by its own prices

Session: 2026-12-01  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

88 of 1171 labels are written on two or more live tickers; the price history calls 72 of those one basket, 6 a family and 10 none at all. 78 groups of true substitutes survive the clique test and 17 carry a premium spread over 0.50 pp (34096 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1669 / 1171 |
| labels on >= 2 live tickers | 88 |
| pairs / priced pairs | 464 / 444 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 72 / 6 / 10 / 0 |
| groups of true substitutes (clique) | 78 |
| groups over the 0.50 pp line | 17 |
| their cost on a 100000 CNY swap | 34096 CNY |
| labels whose class rests on a subset of their pairs | 3 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 科创50ETF (55/66 priced), 银行ETF (15/21 priced), 科创芯片设计ETF (3/6 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.440 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.522 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.445 |
| 卫星ETF | MIXED | 5 | 10 | 0.437 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.414 |
| 港股通科技ETF | NOT_A_BASKET | 2 | 1 | 0.403 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.393 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.387 |
| 电池ETF | MIXED | 3 | 3 | 0.384 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.368 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.361 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.336 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.334 |
| 消费ETF | NOT_A_BASKET | 2 | 1 | 0.328 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (13.82%) | 513100 (19.28%) | 5.45 | 5455 |
| 科创芯片ETF | 588200, 588290, 588750, 588810, 588890, 588920, 588990, 589100, 589130, 589160, 589190 | 588890 (-3.97%) | 589100 (0.28%) | 4.25 | 4249 |
| 科创人工智能ETF | 588730, 588760, 588930, 589010, 589520 | 588760 (-3.63%) | 589010 (0.07%) | 3.69 | 3692 |
| 芯片ETF | 159995, 512760, 516350, 516640, 516920 | 516350 (-2.95%) | 516920 (0.24%) | 3.19 | 3194 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 513380 (-3.45%) | 520920 (-0.46%) | 2.99 | 2993 |
| 科创综指ETF | 589000, 589080, 589600, 589660, 589680, 589800, 589860 | 589800 (-3.06%) | 589600 (-0.20%) | 2.86 | 2856 |
| 日经225ETF | 513000, 513880 | 513880 (1.49%) | 513000 (3.28%) | 1.79 | 1791 |
| 标普500ETF | 513500, 513650 | 513650 (6.91%) | 513500 (8.63%) | 1.72 | 1719 |
| 日经ETF | 159866, 513520 | 159866 (2.34%) | 513520 (3.63%) | 1.28 | 1284 |
| 中证500ETF | 510500, 510510, 510580, 510590, 512500 | 512500 (-1.26%) | 510510 (-0.08%) | 1.18 | 1185 |
| 中证1000ETF | 512100, 516300, 560010, 560110 | 516300 (-1.06%) | 560110 (-0.07%) | 0.99 | 988 |
| A500ETF | 512020, 512050, 560610, 563220, 563360, 563800, 563880 | 563360 (-0.94%) | 512050 (0.05%) | 0.98 | 984 |
| 科创50增强ETF | 588370, 588450, 588460 | 588370 (-0.44%) | 588460 (0.46%) | 0.90 | 901 |
| A500 | 159339, 159360 | 159360 (-0.81%) | 159339 (0.01%) | 0.82 | 818 |
| 沙特ETF | 159329, 520830 | 159329 (-0.60%) | 520830 (0.08%) | 0.69 | 689 |
| 港股通信息技术ETF | 513240, 520710, 526000, 526050 | 520710 (-1.20%) | 513240 (-0.52%) | 0.68 | 679 |
| 恒生生物科技ETF | 513280, 513930 | 513280 (-1.29%) | 513930 (-0.67%) | 0.62 | 620 |

61 further groups are one basket but their premium spread is under the 0.50 pp materiality line (德国ETF, 电力ETF, 稀土ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 光伏ETF, 游戏ETF, 化工ETF, 银行ETF, 恒生ETF, 黄金ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 红利ETF, 货币ETF, 房地产ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 港股通互联网ETF, 港股通消费ETF, 港股通医药ETF, 港股通红利ETF, 港股通央企红利ETF, 新能源车ETF, 创新药ETF, 大数据ETF, 工程机械ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 电网设备ETF, 央企红利ETF, 机器人ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 绿色电力ETF, 沪深300增强ETF, 中证2000ETF, 科创50ETF, 科创新材料ETF, 科创成长ETF, 科创100ETF, 科创医药ETF, 科创200ETF, 科创创业ETF, 科创半导体设备ETF, 科创新能源ETF, 科创芯片设计ETF, 科创创新药ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
