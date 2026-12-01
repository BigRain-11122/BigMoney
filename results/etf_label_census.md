# The board's own labels, adjudicated by its own prices

Session: 2026-11-27  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

92 of 1172 labels are written on two or more live tickers; the price history calls 75 of those one basket, 7 a family and 9 none at all. 82 groups of true substitutes survive the clique test and 22 carry a premium spread over 0.50 pp (77231 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1670 / 1172 |
| labels on >= 2 live tickers | 92 |
| pairs / priced pairs | 569 / 527 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 75 / 7 / 9 / 1 |
| groups of true substitutes (clique) | 82 |
| groups over the 0.50 pp line | 22 |
| their cost on a 100000 CNY swap | 77231 CNY |
| labels whose class rests on a subset of their pairs | 5 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 银行ETF (28/36 priced), 科创50ETF (55/66 priced), 科创芯片设计ETF (3/21 priced), 港股通信息技术ETF (6/10 priced), 人工智能ETF (0/1 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.416 |
| 消费ETF | NOT_A_BASKET | 3 | 3 | 0.556 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.523 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.446 |
| 卫星ETF | MIXED | 5 | 10 | 0.438 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.413 |
| 港股通科技ETF | MIXED | 3 | 3 | 0.402 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.392 |
| 电池ETF | MIXED | 4 | 6 | 0.390 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.387 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.367 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.359 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.334 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 科创50ETF | 588000, 588040, 588050, 588060, 588080, 588090, 588150, 588280, 588870, 588940, 589150 | 588090 (2.00%) | 588940 (18.53%) | 16.53 | 16533 |
| 半导体设备ETF | 560780, 562590 | 562590 (-6.42%) | 560780 (9.76%) | 16.18 | 16184 |
| 科创医药ETF | 588130, 588700 | 588130 (0.11%) | 588700 (6.47%) | 6.36 | 6358 |
| A500ETF | 512020, 512050, 560610, 563220, 563360, 563800, 563880 | 560610 (0.34%) | 563220 (5.62%) | 5.28 | 5282 |
| A500 | 159339, 159360 | 159339 (0.80%) | 159360 (5.61%) | 4.81 | 4809 |
| 恒生生物科技ETF | 513280, 513930 | 513930 (0.99%) | 513280 (5.18%) | 4.19 | 4192 |
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (17.60%) | 513870 (20.49%) | 2.89 | 2892 |
| 恒生ETF | 159920, 513660 | 513660 (-1.05%) | 159920 (1.48%) | 2.53 | 2531 |
| 科创综指ETF | 589000, 589080, 589630, 589660, 589680, 589800, 589860, 589900 | 589860 (0.28%) | 589630 (2.68%) | 2.40 | 2401 |
| 科创200ETF | 588230, 588240, 588270, 588820, 589220 | 589220 (0.22%) | 588270 (2.46%) | 2.24 | 2236 |
| 科创50增强ETF | 588370, 588450, 588460 | 588460 (3.09%) | 588370 (4.80%) | 1.71 | 1714 |
| 标普500ETF | 513500, 513650 | 513650 (9.69%) | 513500 (11.40%) | 1.71 | 1705 |
| 科创新材料ETF | 588010, 588160, 589180 | 588010 (1.63%) | 588160 (3.16%) | 1.53 | 1527 |
| 科创100ETF | 588030, 588120, 588190, 588210, 588220, 588800 | 588190 (0.72%) | 588220 (2.25%) | 1.53 | 1526 |
| 科创成长ETF | 588020, 588110, 589700 | 588020 (0.88%) | 588110 (2.25%) | 1.37 | 1372 |
| 中证500ETF | 510500, 510510, 510580, 510590, 512500, 512510, 561350 | 510590 (0.22%) | 510580 (1.33%) | 1.11 | 1108 |
| 电网设备ETF | 560390, 561380 | 561380 (-0.58%) | 560390 (0.42%) | 1.01 | 1006 |
| 中证800ETF | 515800, 515810 | 515810 (0.08%) | 515800 (1.02%) | 0.94 | 943 |
| 红利低波ETF | 512890, 563020 | 563020 (-1.15%) | 512890 (-0.23%) | 0.92 | 923 |
| 科创新能源ETF | 588830, 589960 | 588830 (-0.09%) | 589960 (0.59%) | 0.68 | 684 |
| 科创芯片设计ETF | 589030, 589070, 589210 | 589030 (0.87%) | 589210 (1.52%) | 0.65 | 654 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 520570 (5.39%) | 520920 (6.04%) | 0.65 | 650 |

60 further groups are one basket but their premium spread is under the 0.50 pp materiality line (德国ETF, 电力ETF, 稀土ETF, 石化ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 光伏ETF, 日经ETF, 游戏ETF, 化工ETF, 银行ETF, 黄金ETF, 芯片ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 红利ETF, 货币ETF, 证券保险ETF, 中证1000ETF, 房地产ETF, 有色金属ETF, 军工ETF, 卫星ETF, 日经225ETF, 港股通互联网ETF, 港股通消费ETF, 港股通科技ETF, 港股通医药ETF, 港股通信息技术ETF, 港股通红利ETF, 港股互联网ETF, 港股通央企红利ETF, 新能源车ETF, 创新药ETF, 食品饮料ETF, 大数据ETF, 工程机械ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 机器人ETF, 消费电子ETF, 电池ETF, 绿色电力ETF, 沪深300增强ETF, 中证2000ETF, 科创芯片ETF, 科创创业ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创创新药ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
