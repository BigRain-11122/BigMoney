# 试验场队列结算：把已经有答案的格子关掉（2026-12-20T20:45:18）

面：`results/bench_cell_settle_apply.json` · 脚本：`scripts/bench_cell_settle_apply.py` · 计划由 `bench_cell_answer_truth.build()` 现推，`check` 逐字比对

> 面状态：**APPLIED**（写于 2026-12-20T20:45:18+08:00，队列字节 661d470db84b…）

## 一句话

队列 43 格：结算前 `ANSWER_OFF_PATH×6、RECORDED×35、UNRUN×2`，可结算 6 格（已写入队列）。

## 已经写进队列的字段

| 格 | 动作 | status | verdict | result | 证据截止 |
|---|---|---|---|---|---|
| `dca_calendar_day_sensitivity` | settle | blocked → done | DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER | `results/etf_book_dca_day_offset.json` | 2026-12-10 |
| `execution_line_1pct_vs_5pct` | settle | blocked → done | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | `results/etf_book_split_fill.json` | 2026-12-11 |
| `factor_family_saturation` | settle | blocked → done | SIX_FACES_IS_FINAL | `results/etf_factor_family_scan.json` | 2026-12-11 |
| `universe_liquidity_gate_width` | settle | blocked → done | GATE_WIDTH_IS_NOT_THE_SOURCE | `results/etf_book_liquidity_gate_width.json` | 2026-12-11 |
| `k_rule_vs_ticket_gap_money` | settle | blocked → done | GAP_IS_CALIBER | `results/etf_book_k_rule_gap_series.json` | 2026-12-11 |
| `floor_refresh_cadence` | settle | blocked → done | GAP_IS_A_FORWARD_LABEL | `results/etf_book_floor_refresh_cadence.json` | 2026-12-11 |

## 为什么这不是记账

`bench_hub` 的取格条件就是 `status in (pending, failed)`，而 `read_verdict()` 只读 `cell['result']` 指向的文件。这个格子的 `result` 指向一张不存在的面，于是答案在盘上、队列看不见——18:14 与 18:34 两拍都已经把它重新捡起来。把它关掉省下的是一次重复烧机，不是一行台账。

## 闸（这些是拒绝的理由，不是描述）

- 竞争探针：CLEAN（probe clean and fresh）
- 队列文件龄：629635.4 秒（< 120 秒视为别的写者还开着它）
- 执行器台账龄：673.5 秒（< 180 秒视为 tick 在跑）
- 结算后自检：`verify_settled()` 会重开 `result` 指向的面，判词与队列不一致就不写。

## 不动的格子（需要判决，不是记账）

- `permit_value_clock_identifiability`：leave_alone —— no artifact and no verdict: honestly not answered
- `premium_universe_restore_check`：leave_alone —— no artifact and no verdict: honestly not answered

## 口径

- 队列 `research/BENCH-QUEUE.json` sha256 `2663428c7462…`（结算前）
- 状态词不是本面判的：`bench_cell_answer_truth.build()` 逐格判 RECORDED / ANSWER_OFF_PATH / UNRUN …，本面只执行它 `settle` 的那些行。
- `refuse` 与 `leave_alone` 一律不动：前者是「状态词与磁盘矛盾，要么补面要么降级」，后者是「真的没答」，两种都不是记账写。

