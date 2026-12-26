# CEO 页面：这一页是哪一天的（r1533）

*由 `scripts/live_book_section_bars.py` 生成；判据见文件头。*

页面头部写着按 2026-12-18 定价，但 73 个带日期的节里只有 34 节真在这一天；其余 25 节不在这一天（最旧停在 2026-12-09（最差 width_fit 落后 7 个交易日）），另外 8 节根本没有日期——它们不是同一根 bar 上的数，读的时候不能互相加减。2 节按设计没有 bar（sources=指针块（只列它引用的文件，本身不是一次测量）、authority=人事年龄（机器多久没写心跳，时间量不是价格日））——它们本来就不量某一天，催它们补日期是催不动的事；4 节欠一个日期（causal_rebuild、gap、cost_depth_year、grid_ladder）——这一桶才是可以催的。反过来有 14 节比页头更新（cash_caliber、cash_handshake、cash_ladder、cash_yield、fill、forward 已到 2026-12-26）：它们读的车道已经走完当天，而这本书自己的面板还停在前一根 bar 上——这两组数同样不能相减，也不能拿新的那组去替这本书定价。这 25 节里，25 节的产物有同名链腿在守；1 节（width_fit 停在 2026-12-09）的日期是它自己的定价输入（按票面那一行定价），重跑守它的腿读的还是同一行——要它站到页头那根 bar 上，得换一张更晚决策日的票面，不是催它重算；其中 2 节自己就带着两根以上的日期（backtest_band：2026-12-11/2026-12-18、fleet：2026-10-30/2026-11-18/2026-12-26）——它们不是「没写日期」，是写了两天的数，本面不替它们挑一天。

页面逐节 bar：头部声明 **2026-12-18**，73 个带日期的节里 **34** 节在这一天，其余 25 节在别的 bar 上（其中 14 节比页头新）。

| 节 | 它停在哪根 bar | 落后（交易日） | 守它的链腿 |
|---|---|---|---|
| width_fit | 2026-12-09 | 7 | 按票面定价（不随 bar 走） |
| alias_census | 2026-12-10 | 6 | alias_census |
| harvest_census | 2026-12-10 | 6 | harvest_census |
| label_census | 2026-12-10 | 6 | label_census |
| ahead_day_weight | 2026-12-11 | 5 | etf_book_ahead_day_weight |
| alias_stability | 2026-12-11 | 5 | alias_stability |
| band_ruler | 2026-12-11 | 5 | etf_book_band_ruler |
| capacity_edge | 2026-12-11 | 5 | capacity_edge |
| capacity_ticket | 2026-12-11 | 5 | capacity_ticket |
| cost_tape | 2026-12-11 | 5 | etf_book_cost_tape |
| do_or_wait | 2026-12-11 | 5 | do_or_wait |
| envelope | 2026-12-11 | 5 | etf_book_nav_envelope |
| …其余 13 节 | | | |

「守它的链腿」是按名字匹配的链清单（腿名含该节的名字或产物名），只回答「有没有一条腿会重跑它」，不回答那条腿上次过没过——这两件事在页面上一向是两个错。标着「页内重算」的节不是没腿跑：这一页每次生成都把它们算一遍，它们停在那天是因为下面那块面板只到那天，动作在上游数据车道，不在本页。标着「窗口段」的节也不是没更新：它本来就是按一整段固定窗口量的，印的那个日期是窗口的终点，要它跟上页头只能把整段窗口重算一遍（那是引擎的活，不是链腿的活）。标着「按票面定价」的节永远不会跟着 bar 走：它的日期是它被定价时用过的那一行票面，重跑一条腿读的还是同一行，换日要换票面。标着「写者 X 已停写」的节是另一回事：腿在，写它的机器不在——本机跑这条腿只是诚实空转，要它前进得等写者回来或明确接管，催本机重跑没有用。印「没有」的那几节，才是这一页真正的缺口。

| 节 | 它已经走到哪根 bar | 比页头新（交易日） |
|---|---|---|
| cash_caliber | 2026-12-25 | 7 |
| cash_handshake | 2026-12-25 | 7 |
| cash_ladder | 2026-12-25 | 7 |
| cash_yield | 2026-12-25 | 7 |
| fill | 2026-12-25 | 7 |
| forward | 2026-12-25 | 7 |
| futures_ladder | 2026-12-25 | 7 |
| futures_sleeve | 2026-12-25 | 7 |
| idle_cash | 2026-12-25 | 7 |
| live_quote | 2026-12-25 | 7 |
| lot_floor | 2026-12-25 | 7 |
| roster_audit | 2026-12-25 | 7 |
| …其余 2 节 | | |

这几节比页头**新**：它们读的车道已经跑完当天，而这本书自己的日线面板还停在页头那根 bar 上。所以它们不是「落后」，是**另一个方向的不一致**——同样不能与页头上的数相加减，也不能拿它们去替这本书定价（书的 bar 由书自己的面板决定，升级要等那条车道到货）。

这 8 节没有任何日期字段，本面**不替它们认领**任何一根 bar：backtest_band, sources, causal_rebuild, gap, cost_depth_year, grid_ladder, authority, fleet。

其中 2 节按设计就不该有 bar（sources、authority）——它们不是测量：
- sources：指针块（只列它引用的文件，本身不是一次测量）
- authority：人事年龄（机器多久没写心跳，时间量不是价格日）

另外 4 节是真的欠一个日期（causal_rebuild, gap, cost_depth_year, grid_ladder）——这一桶可以催，也能被催掉。

其中 2 节其实写了两根以上的日期——本面不挑，把两天的出处照抄在这里：backtest_band（5 名·可执行单口径（本单这份账）.priced_bar=2026-12-11、5 名·beta 覆盖.priced_bar=2026-12-18、12 名·8% 波动目标（生产卡片口径）.priced_bar=2026-12-18）；fleet（board_ts=2026-12-26、rows[0].last_seen=2026-11-18、rows[1].last_seen=2026-10-30、rows[2].last_seen=2026-12-26）。
