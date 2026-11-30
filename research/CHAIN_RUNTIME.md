# 链跑一轮要多久、时间花在哪几条腿上（链自己写的进度件）

generated 2026-11-30T09:37:20 | 快照时点 2026-11-30T09:37:20 | 判词 **CHAIN_OVER_BUDGET**

> 本页是从 `results/_s6chain_progress.bm-c.jsonl` 重算出来的快照（8672 行、1,264,127 字节、sha256 e5a7b230d22e…）。链通常还在跑，所以这页天然落后一趟——`--check` 会把这个落后叫 STALE，而不是把它算成算错。

## 判词

| 项 | 读数 |
|---|---|
| 完整一轮的链（中位） | 91.06 分钟 |
| 本轮预算线 | 20.0 分钟 |
| 参与统计的完整轮数 | 4 |
| 所有轮数 / 没有 chain_done 的 | 310 / 42（13.5%） |
| 正在跑的这一轮 | 第 2315 轮，162/425 腿，38.1%，已 52.8 分钟，3.07 腿/分，按此速还要 85.7 分钟 |

## 时间花在哪几条腿上（近 10 轮完整链，按腿自己的中位耗时）

| 腿 | 出现次数 | 中位耗时(秒) | 最慢(秒) | 占那一轮的比例(中位) |
|---|---|---|---|---|
| `etf_book_atlas_family` | 3 | 1097.9 | 1182.0 | 24.53% |
| `etf_book_pre2020_write` | 3 | 1028.9 | 1224.1 | 10.24% |
| `etf_book_min_capital` | 3 | 399.8 | 424.7 | 9.31% |
| `etf_book_exposure_ladder` | 3 | 394.2 | 412.7 | 3.92% |
| `etf_book_width_return` | 3 | 376.1 | 412.0 | 3.74% |
| `etf_book_exposure_timing` | 3 | 305.6 | 309.6 | 3.04% |
| `etf_equity_alpha` | 2 | 289.4 | 304.4 | 10.27% |
| `etf_book_vol_window_edge` | 3 | 199.4 | 217.6 | 2.05% |
| `vol_target_gate` | 3 | 188.7 | 248.6 | 2.28% |
| `etf_book_vol_window_phase` | 3 | 181.0 | 193.4 | 2.00% |

近 10 轮出现过 403 条不同的腿；上表只是最慢的 10 条，它们合计占一轮的 **14.58%**（中位）。

## 这张面没有回答的

- why a leg is slow: elapsed_sec does not separate computing from waiting on the network, so no cause is claimed here (r1788 family: judge the face that owns the number, not a guess about it)
- work done off the chain: a round's own products are not legs
- which host ran a leg: the file is per machine, and another host writing the same round number would look identical
- a run killed hard leaves no chain_done and prints as aborted, which is honest but does not say whether it was killed or still running -- `snapshot_at` is the tell
