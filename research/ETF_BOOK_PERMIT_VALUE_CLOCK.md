# 许可值的那根钟：冻结是事实，还是观测假象？

> 面 `etf_book_permit_value_clock` · 证据截止 2026-12-11 · 只读（台账 / 日票 / 生产者回执的 git 史）

## 判词

**CLOCK_IDENTIFIABLE**

the value is a genuine step function, not an observation artifact: 3 switches in 22 comparable sessions, and each of the three cells it is the minimum of took only 3/3/3 distinct values over the same span -- the value sits still on most days because the quantiles sit still, not because nobody computed them. The ledger's row dates coincide with every switch because a recorder writes when the value moves; that coincidence is structural and cannot separate the clocks. What the published faces CANNOT answer is whether the cells were re-computed every session: the only receipt-level history is the commit log (62 snapshots, window anchor moved 2 time(s)), and a sparse commit log is not a per-session computation record.

## 三张观测日程

| 尺子 | 观测次数 | 换档次数 | 换档占比 |
|---|---|---|---|
| 地板台账（r2779 用的那张） | 14 | 4 | 29% |
| 日票·可比段（2026-11-11 起） | 22 | 3 | 14% |
| 生产者回执的快照（commit，不是逐场运行记录） | 62 | 3 个不同窗尾 | — |

被排除在可比段之外（旧版回执没有分格字段，值不可比）：2026-11-06、2026-11-09、2026-11-10

## 值的分段（密眼·可比段）

| 值 | 起 | 止 | 交易日数 |
|---|---|---|---|
| 0.432195 | 2026-11-11 | 2026-11-19 | 7 |
| 0.435003 | 2026-11-20 | 2026-11-27 | 5 |
| 0.431646 | 2026-11-30 | 2026-12-08 | 7 |
| 0.402137 | 2026-12-09 | 2026-12-11 | 3 |

换档日：2026-11-20、2026-11-30、2026-12-09

每次换档走的是哪条腿（计算窗推进 / 窗内格子自己移动）：

- 2026-11-20 — cell_moved_in_place
- 2026-11-30 — cell_moved_in_place
- 2026-12-09 — window_advanced

计算窗锚移动：{"2026-11-11": {"from": "2026-10-14", "to": "2026-11-11"}, "2026-12-09": {"from": "2026-11-11", "to": "2026-12-09"}}

签发格（argmin）序列：[{"committed_at": "2026-11-11T20:06", "cell": "universe"}, {"committed_at": "2026-12-09T22:23", "cell": "window_x_universe"}]

## 巧合是怎么造出来的

换档 3 次，落在台账写行日的 3 次——看起来「每次换档都恰好是我们看它的时候」。但台账的定义就是「值变了才写一行」：一个记录器与它记录的东西永远同步，这个巧合是构造性的，不是发现。拿记录器当观测日程，唯一能得到的答案就是「两根钟分不开」。

## 三格各自也是阶梯

| 格 | 观测次数 | 不同取值数 | 换档日 |
|---|---|---|---|
| universe | 22 | 3 | 2026-11-20、2026-11-30 |
| window | 22 | 3 | 2026-11-30、2026-12-09 |
| window_x_universe | 22 | 3 | 2026-11-30、2026-12-09 |

三格在 22 场里各自只取过 3 个值——所以「值冻结」不是没人算，是算出来的分位数本身在连续几场里落在同一个数上。

## 量了什么、量不了什么

量到的：

- the dense ticket series (one file per session)
- each cell's own step count over the same span
- the ledger's row dates

量不到的（如实记）：

- whether the cells were re-computed on sessions with no commit -- the commit log is sparse and is not a per-session computation record
- the producer's own `recomputed_at_bar` -- the field does not exist yet

## 生产者自己的计算窗

回执的 `window.last` 在 commit 快照里只取过 3 个不同值：2026-10-14、2026-11-11、2026-12-09。它跟着决策 bar 走，不跟着会话走；但 commit 是稀疏的，所以这只能说明「窗锚何时被推到新 bar」，不能说明「每场都算了」。

## 若要自报（最小字段）

- recomputed_at_bar -- the bar the cells were last computed from (today the reader must infer it from `window.last`)
- value_carried_since_bar -- the bar at which permitted_k last changed; makes 'frozen' a published fact instead of an inference
- argmin_cell -- already published as `k_issued_cell` on the rulers face, but not copied onto the permission receipt or the ticket

## 出处

- calendar：`data/exchange_calendar.csv`
- ledger：`results/etf_book_floor_ledger.json`
- rulers_history：`git log -- results/etf_book_size_rulers_decision.json`
- tickets：`results/etf_book_order/TICKET-*.json`
