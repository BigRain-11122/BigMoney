# CEO 页面：这一页是哪一天的（r1533）

*由 `scripts/live_book_section_bars.py` 生成；判据见文件头。*

页面头部写着按 2026-12-03 定价，但 74 个带日期的节里只有 57 节真在这一天；其余 17 节不在这一天（最旧停在 2026-11-11（最差 width_fit 落后 16 个交易日）），另外 4 节根本没有日期——它们不是同一根 bar 上的数，读的时候不能互相加减。2 节按设计没有 bar（sources=指针块（只列它引用的文件，本身不是一次测量）、authority=人事年龄（机器多久没写心跳，时间量不是价格日））——它们本来就不量某一天，催它们补日期是催不动的事。这 17 节里，17 节的产物有同名链腿在守；1 节（width_fit 停在 2026-11-11）的日期是它自己的定价输入（按票面那一行定价），重跑守它的腿读的还是同一行——要它站到页头那根 bar 上，得换一张更晚决策日的票面，不是催它重算；其中 2 节自己就带着两根以上的日期（research_arc：2026-12-02/2026-12-03、fleet：2026-10-30/2026-11-18/2026-12-04）——它们不是「没写日期」，是写了两天的数，本面不替它们挑一天。

页面逐节 bar：头部声明 **2026-12-03**，74 个带日期的节里 **57** 节在这一天，其余 17 节在别的 bar 上。

| 节 | 它停在哪根 bar | 落后（交易日） | 守它的链腿 |
|---|---|---|---|
| width_fit | 2026-11-11 | 16 | 按票面定价（不随 bar 走） |
| capital | 2026-12-02 | 1 | etf_book_min_capital |
| cash_caliber | 2026-12-02 | 1 | etf_book_cash_caliber_band |
| closed_axes | 2026-12-02 | 1 | etf_book_closed_axes |
| cost_tape | 2026-12-02 | 1 | etf_book_cost_tape |
| entry_gate | 2026-12-02 | 1 | etf_book_entry_gate |
| family_coherence | 2026-12-02 | 1 | etf_book_phase_atlas_arms |
| floor_provenance | 2026-12-02 | 1 | floor_provenance、floor_provenance_write |
| futures_sleeve | 2026-12-02 | 1 | futures_sleeve_economics |
| harvest_census | 2026-12-02 | 1 | harvest_census |
| leg_split | 2026-12-02 | 1 | etf_book_leg_attribution |
| lookahead | 2026-12-02 | 1 | etf_book_lookahead、etf_book_lookahead_write |
| …其余 5 节 | | | |

「守它的链腿」是按名字匹配的链清单（腿名含该节的名字或产物名），只回答「有没有一条腿会重跑它」，不回答那条腿上次过没过——这两件事在页面上一向是两个错。标着「页内重算」的节不是没腿跑：这一页每次生成都把它们算一遍，它们停在那天是因为下面那块面板只到那天，动作在上游数据车道，不在本页。标着「窗口段」的节也不是没更新：它本来就是按一整段固定窗口量的，印的那个日期是窗口的终点，要它跟上页头只能把整段窗口重算一遍（那是引擎的活，不是链腿的活）。标着「按票面定价」的节永远不会跟着 bar 走：它的日期是它被定价时用过的那一行票面，重跑一条腿读的还是同一行，换日要换票面。标着「写者 X 已停写」的节是另一回事：腿在，写它的机器不在——本机跑这条腿只是诚实空转，要它前进得等写者回来或明确接管，催本机重跑没有用。印「没有」的那几节，才是这一页真正的缺口。

这 4 节没有任何日期字段，本面**不替它们认领**任何一根 bar：sources, research_arc, authority, fleet。

其中 2 节按设计就不该有 bar（sources、authority）——它们不是测量：
- sources：指针块（只列它引用的文件，本身不是一次测量）
- authority：人事年龄（机器多久没写心跳，时间量不是价格日）

其中 2 节其实写了两根以上的日期——本面不挑，把两天的出处照抄在这里：research_arc（rows[0].evidence_cutoff=2026-12-03、rows[1].evidence_cutoff=2026-12-03、rows[2].evidence_cutoff=2026-12-02、cutoffs[0]=2026-12-02、cutoffs[1]=2026-12-03）；fleet（board_ts=2026-12-04、rows[0].last_seen=2026-11-18、rows[1].last_seen=2026-10-30、rows[2].last_seen=2026-12-04）。
