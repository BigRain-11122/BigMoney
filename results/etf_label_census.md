# The board's own labels, adjudicated by its own prices

Session: 2026-12-04  |  ruler: median |day change| of the gap <= 0.30 pp on >= 120 common days

87 of 1170 labels are written on two or more live tickers; the price history calls 69 of those one basket, 7 a family and 10 none at all. 75 groups of true substitutes survive the clique test and 19 carry a premium spread over 0.50 pp (31711 CNY on a 100000 CNY swap)

| reading | value |
|---|---|
| board rows / labels | 1669 / 1170 |
| labels on >= 2 live tickers | 87 |
| pairs / priced pairs | 501 / 470 |
| ONE_BASKET / MIXED / NOT_A_BASKET / UNPRICED | 69 / 7 / 10 / 1 |
| groups of true substitutes (clique) | 75 |
| groups over the 0.50 pp line | 19 |
| their cost on a 100000 CNY swap | 31711 CNY |
| labels whose class rests on a subset of their pairs | 5 |

A class read off a subset is marked `*` below; the unpriced pairs are listed in the JSON under each family's `unpriced` key (short history or no panel), and a pair that could not be priced is never counted as a basket.

Partial: 银行ETF (21/28 priced), 科创50ETF (55/66 priced), 科创芯片设计ETF (3/6 priced), 港股通信息技术ETF (6/15 priced), A股ETF (0/1 priced)

## where the name and the price disagree

| label | class | live | priced pairs | worst median pp |
|---|---|---|---|---|
| 有色ETF | NOT_A_BASKET | 2 | 1 | 1.416 |
| 消费ETF | NOT_A_BASKET | 3 | 3 | 0.556 |
| 通信ETF | NOT_A_BASKET | 3 | 3 | 0.527 |
| 港股通央企红利ETF | MIXED | 3 | 3 | 0.446 |
| 卫星ETF | MIXED | 5 | 10 | 0.434 |
| 创新药ETF | MIXED | 4 | 6 | 0.434 |
| 港股科技ETF | NOT_A_BASKET | 2 | 1 | 0.415 |
| 港股通科技ETF | NOT_A_BASKET | 2 | 1 | 0.402 |
| 价值ETF | NOT_A_BASKET | 2 | 1 | 0.392 |
| 港股通红利ETF | MIXED | 3 | 3 | 0.387 |
| 电池ETF | MIXED | 3 | 3 | 0.386 |
| 半导体设备ETF | MIXED | 3 | 3 | 0.368 |
| 港股通创新药ETF | NOT_A_BASKET | 2 | 1 | 0.355 |
| 港股创新药ETF | NOT_A_BASKET | 2 | 1 | 0.335 |
| 港股通金融ETF | NOT_A_BASKET | 2 | 1 | 0.334 |
| 软件ETF | MIXED | 4 | 6 | 0.315 |
| 医药ETF | NOT_A_BASKET | 2 | 1 | 0.307 |

## the groups a reader may switch inside

| label(s) | members | cheapest | dearest | spread pp | cost CNY |
|---|---|---|---|---|---|
| 中证1000ETF | 512100, 516300, 560010, 560110 | 560010 (-3.92%) | 516300 (0.09%) | 4.00 | 4003 |
| 纳指ETF | 159941, 513100, 513110, 513870 | 513110 (13.63%) | 513100 (17.18%) | 3.55 | 3548 |
| 机器人ETF | 560770, 562500 | 562500 (-3.08%) | 560770 (-0.17%) | 2.91 | 2910 |
| 科创综指ETF | 589000, 589080, 589600, 589660, 589680, 589800, 589900 | 589600 (-2.36%) | 589080 (0.38%) | 2.75 | 2745 |
| 港股通互联网ETF | 513040, 520650, 520910 | 513040 (-3.12%) | 520910 (-0.43%) | 2.70 | 2695 |
| 中证500ETF | 510500, 510510, 510580, 512500 | 510500 (-2.82%) | 510510 (-0.14%) | 2.67 | 2674 |
| 科创芯片ETF | 588200, 588290, 588750, 588810, 588890, 588920, 588990, 589100, 589130, 589160, 589190 | 588290 (-2.24%) | 589100 (0.42%) | 2.66 | 2657 |
| 标普500ETF | 513500, 513650 | 513650 (7.23%) | 513500 (9.13%) | 1.90 | 1898 |
| 证券ETF | 159841, 512570, 512880, 512900, 515010, 515850, 560090, 560400 | 159841 (-1.72%) | 560400 (-0.03%) | 1.69 | 1690 |
| 科创50增强ETF | 588370, 588450, 588460 | 588450 (-0.62%) | 588370 (0.44%) | 1.05 | 1053 |
| 恒生ETF | 159920, 513660 | 513660 (-1.85%) | 159920 (-1.03%) | 0.82 | 816 |
| 科创成长ETF | 588020, 588110, 589700 | 588020 (0.12%) | 589700 (0.84%) | 0.72 | 720 |
| 恒生生物科技ETF | 513280, 513930 | 513280 (-1.49%) | 513930 (-0.79%) | 0.70 | 704 |
| 恒生科技ETF | 513010, 513130, 513180, 513260, 513380, 513580, 520570, 520920 | 513380 (-0.44%) | 513010 (0.22%) | 0.66 | 661 |
| 日经ETF | 159866, 513520 | 159866 (-0.22%) | 513520 (0.41%) | 0.63 | 626 |
| 稀土ETF | 159713, 516150, 516780 | 159713 (-0.31%) | 516780 (0.29%) | 0.60 | 602 |
| 房地产ETF | 512200, 515060 | 512200 (-0.07%) | 515060 (0.52%) | 0.58 | 583 |
| 科创50ETF | 588000, 588040, 588050, 588060, 588080, 588090, 588150, 588280, 588870, 588940, 589150 | 588050 (-0.12%) | 589150 (0.45%) | 0.57 | 568 |
| 科创200ETF | 588230, 588240, 588270, 588820, 589220 | 588270 (-0.12%) | 588820 (0.44%) | 0.56 | 557 |

56 further groups are one basket but their premium spread is under the 0.50 pp materiality line (A500, 德国ETF, 电力ETF, 旅游ETF, 传媒ETF, 农业ETF, 医疗ETF, 金ETF, 券商ETF, 影视ETF, 光伏ETF, 游戏ETF, 化工ETF, 银行ETF, 黄金ETF, 芯片ETF, 电子ETF, 上证50ETF, 上证指数ETF, 沪深300ETF, 红利ETF, 货币ETF, A500ETF, 证券保险ETF, 有色金属ETF, 军工ETF, 卫星ETF, 红利低波ETF, 日经225ETF, 港股通消费ETF, 港股通医药ETF, 港股通信息技术ETF, 港股通红利ETF, 港股通央企红利ETF, 新能源车ETF, 创新药ETF, 食品饮料ETF, 大数据ETF, 金融科技ETF, 工程机械ETF, 新能源ETF, 云计算ETF, 电网设备ETF, 半导体设备ETF, 消费电子ETF, 电池ETF, 中证2000ETF, 科创新材料ETF, 科创100ETF, 科创医药ETF, 科创创业ETF, 科创半导体设备ETF, 科创人工智能ETF, 科创新能源ETF, 科创芯片设计ETF, 科创创新药ETF).

## chains that are not cliques (no money priced inside them)

- 软件ETF: 159852, 515230, 561010, 562930 -- A~B and B~C is not A~C; not every pair inside was accepted

## what this face does not say

- one session of premiums and one price history per pair: the group says these tickers hold the same basket, it does not say the basket is worth its price
- the money line is the dearest-vs-cheapest premium INSIDE an accepted group on a 100000 CNY swap; it is the cost of an avoidable choice, not a return
- a label with unpriced pairs carries n_priced < n_pairs; those pairs are unknown, never baskets
- the 0.30 pp line is the r1803 ruler; --check echoes it, so a refit is a new face and not a silent edit
- labels are the board's own residual names after the house prefix is stripped; two different words for one basket (alias families) are NOT merged here
