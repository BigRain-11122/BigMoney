# The board's own labels, adjudicated by its own prices

Session: 2026-12-03  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

82 of 1170 labels are written on two or more live tickers; the price history calls 67 of those one basket, 6 a family and 9 none at all. 73 groups of true substitutes survive the clique test and 8 carry a premium spread over 0.50 pp (9480 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1669 / 1170 |
| labels on >= 2 live tickers | 82 |
| pairs / priced pairs | 436 / 425 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 67 / 6 / 9 / 0 |
| groups of true substitutes (clique) | 73 |
| groups over the 0.50 pp line | 8 |
| their cost on a 100000 CNY swap | 9480 CNY |
| labels whose class rests on a subset of their pairs | 1 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 科创50ETF (55/66 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.440 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.525 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.445 |
| 卫星ETF | MIXED | 5 | 10 | 0.435 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.416 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.393 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.386 |
| 电池ETF | MIXED | 3 | 3 | 0.385 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.368 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.357 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 消费ETF | NOT_A_BASKET | 2 | 1 | 0.328 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (15.82%) | 513100 (19.42%) | 3.60 | 3596 |
| 标普500ETF | 513500, 513650 | 513650 (9.60%) | 513500 (11.17%) | 1.57 | 1571 |
| 科创50ETF | 588000, 588040, 588050, 588060, 588080, 588090, 588150, 588280, 588870, 588940, 589150 | 588280 (-1.29%) | 588050 (-0.17%) | 1.12 | 1123 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 513130 (-0.50%) | 520920 (0.45%) | 0.95 | 952 |
| 中证1000ETF | 512100, 516300, 560010, 560110 | 516300 (0.01%) | 560010 (0.61%) | 0.60 | 596 |
| 中证2000ETF | 562660, 563300 | 563300 (0.01%) | 562660 (0.59%) | 0.58 | 585 |
| 科创100ETF | 588030, 588120, 588190, 588210, 588220, 588800 | 588120 (-0.38%) | 588030 (0.15%) | 0.53 | 534 |
| 港股通央企红利ETF | 513910, 513920 | 513920 (-1.39%) | 513910 (-0.86%) | 0.52 | 522 |

65 further groups are one basket but their premium spread is under the 0.50 pp materiality line (A500, 德国ETF, 电力ETF, 稀土ETF, 石化ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 证券ETF, 券商ETF, 软件ETF, 影视ETF, 光伏ETF, 日经ETF, 游戏ETF, 化工ETF, 银行ETF, 恒生ETF, 黄金ETF, 芯片ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 中证500ETF, 红利ETF, 货币ETF, A500ETF, 房地产ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 日经225ETF, 港股通互联网ETF, 港股通消费ETF, 港股通医药ETF, 港股通信息技术ETF, 恒生生物科技ETF, 港股通红利ETF, 新能源车ETF, 创新药ETF, 食品饮料ETF, 大数据ETF, 工程机械ETF, 新能源ETF, 金融科技ETF, 云计算ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 科创新材料ETF, 科创成长ETF, 科创医药ETF, 科创芯片ETF, 科创200ETF, 科创创业ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创新能源ETF, 科创综指ETF, 科创芯片设计ETF, 科创创新药ETF).

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
