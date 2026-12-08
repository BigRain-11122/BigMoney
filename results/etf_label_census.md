# The board's own labels, adjudicated by its own prices

Session: 2026-12-08  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

81 of 1126 labels are written on two or more live tickers; the price history calls 70 of those one basket, 6 a family and 5 none at all. 76 groups of true substitutes survive the clique test and 10 carry a premium spread over 0.50 pp (25592 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1589 / 1126 |
| labels on >= 2 live tickers | 81 |
| pairs / priced pairs | 428 / 406 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 70 / 6 / 5 / 0 |
| groups of true substitutes (clique) | 76 |
| groups over the 0.50 pp line | 10 |
| their cost on a 100000 CNY swap | 25592 CNY |
| labels whose class rests on a subset of their pairs | 3 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 银行ETF (21/28 priced), 科创50ETF (55/66 priced), 港股通信息技术ETF (6/10 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 消费ETF | MIXED | 3 | 3 | 0.557 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.527 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 卫星ETF | MIXED | 5 | 10 | 0.431 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.415 |
| 港股通科技ETF | MIXED | 3 | 3 | 0.402 |
| 电池ETF | MIXED | 3 | 3 | 0.386 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.369 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.355 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 军工ETF | 512560, 512660, 512680, 512810 | 512810 (-0.11%) | 512560 (3.97%) | 4.08 | 4076 |
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (16.45%) | 513100 (20.36%) | 3.91 | 3912 |
| 有色金属ETF | 512400, 516650 | 516650 (0.02%) | 512400 (3.67%) | 3.65 | 3648 |
| 中证1000ETF | 512100, 560010, 560110 | 560010 (0.12%) | 512100 (3.40%) | 3.28 | 3280 |
| 科创芯片ETF | 588200, 588290, 588750, 588810, 588890, 588920, 588990, 589100, 589130, 589160, 589190 | 588920 (0.07%) | 588750 (3.24%) | 3.17 | 3174 |
| 工程机械ETF | 515970, 560280 | 515970 (-0.12%) | 560280 (1.98%) | 2.10 | 2098 |
| 标普500ETF | 513500, 513650 | 513650 (9.70%) | 513500 (11.40%) | 1.70 | 1702 |
| 农业ETF | 159825, 516810 | 159825 (0.10%) | 516810 (1.69%) | 1.60 | 1596 |
| 日经ETF | 159866, 513520 | 159866 (1.40%) | 513520 (2.93%) | 1.53 | 1533 |
| 恒生生物科技ETF | 513280, 513930 | 513280 (-1.49%) | 513930 (-0.92%) | 0.57 | 574 |

66 further groups are one basket but their premium spread is under the 0.50 pp materiality line (A500, 德国ETF, 电力ETF, 稀土ETF, 旅游ETF, 传媒ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 光伏ETF, 游戏ETF, 化工ETF, 银行ETF, 恒生ETF, 消费ETF, 黄金ETF, 芯片ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 红利ETF, 货币ETF, A500ETF, 房地产ETF, 卫星ETF, 红利低波ETF, 日经225ETF, 恒生科技ETF, 港股通互联网ETF, 港股通消费ETF, 港股通科技ETF, 港股通医药ETF, 港股通信息技术ETF, 港股互联网ETF, 新能源车ETF, 创新药ETF, 大数据ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 中证500增强ETF, 电网设备ETF, 机器人ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 绿色电力ETF, 中证2000ETF, 科创50ETF, 科创新材料ETF, 科创成长ETF, 科创100ETF, 科创200ETF, 科创创业ETF, 科创50增强ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创新能源ETF, 科创综指ETF, 科创芯片设计ETF, 科创创新药ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
