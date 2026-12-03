# The board's own labels, adjudicated by its own prices

Session: 2026-12-02  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

84 of 1171 labels are written on two or more live tickers; the price history calls 69 of those one basket, 6 a family and 9 none at all. 75 groups of true substitutes survive the clique test and 11 carry a premium spread over 0.50 pp (17883 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1669 / 1171 |
| labels on >= 2 live tickers | 84 |
| pairs / priced pairs | 464 / 434 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 69 / 6 / 9 / 0 |
| groups of true substitutes (clique) | 75 |
| groups over the 0.50 pp line | 11 |
| their cost on a 100000 CNY swap | 17883 CNY |
| labels whose class rests on a subset of their pairs | 4 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 银行ETF (21/28 priced), 科创50ETF (55/66 priced), 科创芯片设计ETF (3/6 priced), 港股通信息技术ETF (6/15 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.461 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.523 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.445 |
| 卫星ETF | MIXED | 5 | 10 | 0.436 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.415 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.394 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.387 |
| 电池ETF | MIXED | 3 | 3 | 0.385 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.367 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.359 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.334 |
| 消费ETF | NOT_A_BASKET | 2 | 1 | 0.328 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (15.69%) | 513100 (19.91%) | 4.22 | 4221 |
| 科创100ETF | 588030, 588120, 588190, 588220, 588800 | 588030 (0.06%) | 588220 (2.40%) | 2.34 | 2337 |
| 半导体设备ETF | 560780, 562590 | 562590 (0.14%) | 560780 (2.45%) | 2.31 | 2307 |
| 芯片ETF | 159995, 512760, 516350, 516640, 516920 | 512760 (-0.01%) | 516350 (2.10%) | 2.11 | 2111 |
| 标普500ETF | 513500, 513650 | 513650 (8.85%) | 513500 (10.39%) | 1.54 | 1541 |
| 中证1000ETF | 512100, 516300, 560010, 560110 | 512100 (-0.16%) | 560110 (1.32%) | 1.48 | 1482 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 513130 (-1.47%) | 520920 (-0.21%) | 1.26 | 1260 |
| 日经225ETF | 513000, 513880 | 513880 (1.43%) | 513000 (2.22%) | 0.78 | 782 |
| 恒生生物科技ETF | 513280, 513930 | 513280 (-1.45%) | 513930 (-0.80%) | 0.64 | 642 |
| 港股通信息技术ETF | 513240, 520710, 526000, 526050 | 520710 (-1.36%) | 513240 (-0.74%) | 0.62 | 617 |
| 中证2000ETF | 562660, 563300 | 563300 (1.40%) | 562660 (1.98%) | 0.58 | 583 |

64 further groups are one basket but their premium spread is under the 0.50 pp materiality line (A500, 德国ETF, 电力ETF, 稀土ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 光伏ETF, 日经ETF, 游戏ETF, 化工ETF, 银行ETF, 恒生ETF, 黄金ETF, 电子ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 红利ETF, 货币ETF, A500ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 港股通互联网ETF, 港股通消费ETF, 港股通医药ETF, 港股通红利ETF, 港股通央企红利ETF, 新能源车ETF, 创新药ETF, 食品饮料ETF, 大数据ETF, 中证800ETF, 工程机械ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 电网设备ETF, 机器人ETF, 消费电子ETF, 电池ETF, 绿色电力ETF, 科创50ETF, 科创新材料ETF, 科创成长ETF, 科创医药ETF, 科创200ETF, 科创芯片ETF, 科创50增强ETF, 科创创业ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创新能源ETF, 科创综指ETF, 科创芯片设计ETF, 科创创新药ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
