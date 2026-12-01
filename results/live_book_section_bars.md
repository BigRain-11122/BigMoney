# CEO 页面：这一页是哪一天的（r1533）

*由 `scripts/live_book_section_bars.py` 生成；判据见文件头。*

页面头部写着按 2026-12-01 定价，但 73 个带日期的节里只有 55 节真在这一天；其余 18 节不在这一天（最旧停在 2026-11-17（最差 alias_census 落后 10 个交易日）），另外 5 节根本没有日期——它们不是同一根 bar 上的数，读的时候不能互相加减。2 节按设计没有 bar（sources=指针块（只列它引用的文件，本身不是一次测量）、authority=人事年龄（机器多久没写心跳，时间量不是价格日））——它们本来就不量某一天，催它们补日期是催不动的事；1 节欠一个日期（sellability）——这一桶才是可以催的。这 18 节里，18 节的产物有同名链腿在守；另外 1 节 sample_window（2020-01-01 至 2026-11-30） 讲的是一整段固定窗口，它印的日期就是那段窗口自己的终点，不是某一根 bar 没跟上——要它站到页头那根 bar 上，等于把整段窗口重新定价一遍；其中 2 节自己就带着两根以上的日期（research_arc：2026-11-30/2026-12-01、fleet：2026-10-30/2026-11-18/2026-12-01/2026-12-02）——它们不是「没写日期」，是写了两天的数，本面不替它们挑一天。

页面逐节 bar：头部声明 **2026-12-01**，73 个带日期的节里 **55** 节在这一天，其余 18 节在别的 bar 上。

| 节 | 它停在哪根 bar | 落后（交易日） | 守它的链腿 |
|---|---|---|---|
| alias_census | 2026-11-17 | 10 | alias_census |
| harvest_census | 2026-11-17 | 10 | harvest_census |
| alias_stability | 2026-11-19 | 8 | alias_stability |
| era_capacity | 2026-11-19 | 8 | era_capacity_write |
| closed_axes | 2026-11-20 | 7 | etf_book_closed_axes |
| width_fit | 2026-11-26 | 3 | etf_book_width_fit |
| cost_tape | 2026-11-30 | 1 | etf_book_cost_tape |
| derisk | 2026-11-30 | 1 | derisk_rule |
| family_coherence | 2026-11-30 | 1 | etf_book_phase_atlas_arms |
| floor_provenance | 2026-11-30 | 1 | floor_provenance、floor_provenance_write |
| futures_hedge | 2026-11-30 | 1 | etf_book_ceo_page |
| futures_hedge_tail | 2026-11-30 | 1 | etf_book_ceo_page |
| …其余 6 节 | | | |

「守它的链腿」是按名字匹配的链清单（腿名含该节的名字或产物名），只回答「有没有一条腿会重跑它」，不回答那条腿上次过没过——这两件事在页面上一向是两个错。标着「页内重算」的节不是没腿跑：这一页每次生成都把它们算一遍，它们停在那天是因为下面那块面板只到那天，动作在上游数据车道，不在本页。标着「窗口段」的节也不是没更新：它本来就是按一整段固定窗口量的，印的那个日期是窗口的终点，要它跟上页头只能把整段窗口重算一遍（那是引擎的活，不是链腿的活）。印「没有」的那几节，才是这一页真正的缺口。

这 5 节没有任何日期字段，本面**不替它们认领**任何一根 bar：sources, research_arc, sellability, authority, fleet。

其中 2 节按设计就不该有 bar（sources、authority）——它们不是测量：
- sources：指针块（只列它引用的文件，本身不是一次测量）
- authority：人事年龄（机器多久没写心跳，时间量不是价格日）

另外 1 节是真的欠一个日期（sellability）——这一桶可以催，也能被催掉。

其中 2 节其实写了两根以上的日期——本面不挑，把两天的出处照抄在这里：research_arc（rows[0].evidence_cutoff=2026-12-01、rows[1].evidence_cutoff=2026-12-01、rows[2].evidence_cutoff=2026-11-30、cutoffs[0]=2026-11-30、cutoffs[1]=2026-12-01）；fleet（board_ts=2026-12-02、rows[0].last_seen=2026-11-18、rows[1].last_seen=2026-10-30、rows[2].last_seen=2026-12-01）。
