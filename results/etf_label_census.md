# The board's own labels, adjudicated by its own prices

Session: 2026-12-10  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

70 of 1082 labels are written on two or more live tickers; the price history calls 63 of those one basket, 5 a family and 2 none at all. 68 groups of true substitutes survive the clique test and 13 carry a premium spread over 0.50 pp (16612 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1509 / 1082 |
| labels on >= 2 live tickers | 70 |
| pairs / priced pairs | 421 / 387 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 63 / 5 / 2 / 0 |
| groups of true substitutes (clique) | 68 |
| groups over the 0.50 pp line | 13 |
| their cost on a 100000 CNY swap | 16612 CNY |
| labels whose class rests on a subset of their pairs | 4 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 银行ETF (21/28 priced), 科创50ETF (55/66 priced), 科创芯片设计ETF (3/15 priced), 港股通信息技术ETF (6/10 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 通信ETF | NOT_A_BASKET | 2 | 1 | 0.527 |
| 卫星ETF | MIXED | 5 | 10 | 0.434 |
| 创新药ETF | MIXED | 3 | 3 | 0.434 |
| 港股通科技ETF | MIXED | 3 | 3 | 0.402 |
| 电池ETF | MIXED | 3 | 3 | 0.385 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.370 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 半导体设备ETF | 560780, 562590 | 562590 (0.07%) | 560780 (2.81%) | 2.74 | 2739 |
| 纳指ETF | 159941, 513110 | 513110 (14.27%) | 159941 (16.84%) | 2.57 | 2566 |
| 标普500ETF | 513500, 513650 | 513650 (8.96%) | 513500 (10.65%) | 1.69 | 1689 |
| 日经ETF | 159866, 513520 | 159866 (1.50%) | 513520 (3.05%) | 1.55 | 1550 |
| 黄金ETF | 159934, 518660, 518800, 518850, 518880 | 518850 (-0.67%) | 518880 (0.47%) | 1.13 | 1134 |
| 金ETF | 159834, 518600, 518680 | 159834 (-0.46%) | 518600 (0.66%) | 1.12 | 1120 |
| 恒生生物科技ETF | 513280, 513930 | 513280 (-0.98%) | 513930 (0.06%) | 1.04 | 1045 |
| 科创芯片ETF | 588200, 588290, 588750, 588810, 588890, 588920, 588990, 589100, 589130, 589160, 589190 | 588920 (-0.19%) | 589190 (0.84%) | 1.02 | 1022 |
| 芯片ETF | 159995, 512760, 516350, 516640, 516920 | 516640 (-0.10%) | 516350 (0.86%) | 0.96 | 961 |
| A500ETF | 512020, 512050, 560610, 563220, 563360, 563800, 563880 | 512050 (0.03%) | 563220 (0.82%) | 0.79 | 788 |
| A500 | 159339, 159360 | 159339 (-0.06%) | 159360 (0.71%) | 0.77 | 771 |
| 日经225ETF | 513000, 513880 | 513000 (2.46%) | 513880 (3.12%) | 0.66 | 663 |
| 科创50ETF | 588000, 588040, 588050, 588060, 588080, 588090, 588150, 588280, 588870, 588940, 589150 | 588870 (-0.03%) | 588080 (0.54%) | 0.56 | 565 |

55 further groups are one basket but their premium spread is under the 0.50 pp materiality line (德国ETF, 电力ETF, 稀土ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 光伏ETF, 化工ETF, 银行ETF, 恒生ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 红利ETF, 货币ETF, 中证1000ETF, 房地产ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 恒生科技ETF, 港股通互联网ETF, 港股通消费ETF, 港股通科技ETF, 港股通信息技术ETF, 新能源车ETF, 创新药ETF, 大数据ETF, 工程机械ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 电网设备ETF, 机器人ETF, 消费电子ETF, 电池ETF, 中证2000ETF, 科创新材料ETF, 科创成长ETF, 科创100ETF, 科创200ETF, 科创创业ETF, 科创50增强ETF, 科创人工智能ETF, 科创新能源ETF, 科创综指ETF, 科创芯片设计ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
