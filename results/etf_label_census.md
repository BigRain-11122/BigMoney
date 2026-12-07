# The board's own labels, adjudicated by its own prices

Session: 2026-12-07  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

85 of 1170 labels are written on two or more live tickers; the price history calls 69 of those one basket, 8 a family and 8 none at all. 76 groups of true substitutes survive the clique test and 11 carry a premium spread over 0.50 pp (15037 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1669 / 1170 |
| labels on >= 2 live tickers | 85 |
| pairs / priced pairs | 463 / 445 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 69 / 8 / 8 / 0 |
| groups of true substitutes (clique) | 76 |
| groups over the 0.50 pp line | 11 |
| their cost on a 100000 CNY swap | 15037 CNY |
| labels whose class rests on a subset of their pairs | 3 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 科创50ETF (55/66 priced), 科创芯片设计ETF (3/6 priced), 港股通信息技术ETF (6/10 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.392 |
| 消费ETF | MIXED | 5 | 10 | 0.564 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.528 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.447 |
| 创新药ETF | MIXED | 3 | 3 | 0.434 |
| 卫星ETF | MIXED | 5 | 10 | 0.433 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.414 |
| 港股通科技ETF | MIXED | 3 | 3 | 0.401 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.393 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.387 |
| 电池ETF | MIXED | 3 | 3 | 0.386 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.369 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.354 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.334 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (10.99%) | 513100 (15.02%) | 4.03 | 4029 |
| 影视ETF | 159855, 516620 | 516620 (-1.87%) | 159855 (-0.08%) | 1.79 | 1785 |
| 标普500ETF | 513500, 513650 | 513650 (6.52%) | 513500 (8.26%) | 1.74 | 1737 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 513130 (-0.73%) | 520920 (0.81%) | 1.54 | 1541 |
| 红利ETF | 510880, 515180 | 510880 (-0.08%) | 515180 (1.17%) | 1.24 | 1244 |
| 恒生ETF | 159920, 513660 | 513660 (-1.09%) | 159920 (-0.05%) | 1.04 | 1041 |
| 日经ETF | 159866, 513520 | 159866 (1.63%) | 513520 (2.49%) | 0.86 | 861 |
| A500ETF | 512020, 512050, 560610, 563220, 563360, 563800, 563880 | 563220 (-0.76%) | 512050 (0.08%) | 0.84 | 840 |
| 科创医药ETF | 588130, 588700 | 588700 (-0.84%) | 588130 (-0.01%) | 0.83 | 827 |
| 科创100ETF | 588030, 588120, 588190, 588210, 588220, 588800 | 588220 (-0.45%) | 588120 (0.17%) | 0.62 | 618 |
| 科创200ETF | 588230, 588240, 588270, 588820, 589220 | 588230 (-0.33%) | 589220 (0.19%) | 0.51 | 513 |

65 further groups are one basket but their premium spread is under the 0.50 pp materiality line (A500, 德国ETF, 电力ETF, 稀土ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 光伏ETF, 游戏ETF, 化工ETF, 银行ETF, 黄金ETF, 芯片ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 货币ETF, 中证1000ETF, 房地产ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 日经225ETF, 港股通互联网ETF, 港股通消费ETF, 港股通科技ETF, 港股通医药ETF, 港股通信息技术ETF, 恒生生物科技ETF, 港股通红利ETF, 港股通央企红利ETF, 新能源车ETF, 创新药ETF, 食品饮料ETF, 大数据ETF, 工程机械ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 电网设备ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 沪深300增强ETF, 中证2000ETF, 科创50ETF, 科创新材料ETF, 科创成长ETF, 科创芯片ETF, 科创创业ETF, 科创50增强ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创新能源ETF, 科创综指ETF, 科创芯片设计ETF, 科创创新药ETF).

## chains that are not cliques (no money priced inside them)

- 消费ETF: 159928, 510630, 512600, 560680 -- A~B and B~C is not A~C; not every pair inside was accepted

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
