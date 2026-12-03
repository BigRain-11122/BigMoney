# 试验场队列结算：把已经有答案的格子关掉（2026-12-03T18:50:58）

面：`results/bench_cell_settle_apply.json` · 脚本：`scripts/bench_cell_settle_apply.py` · 计划由 `bench_cell_answer_truth.build()` 现推，`check` 逐字比对

> 面状态：**APPLIED**（写于 2026-12-03T18:50:58+08:00，队列字节 f95d8119b8da…）

## 一句话

队列 33 格：结算前 `ANSWER_OFF_PATH×1、RECORDED×32`，可结算 1 格（已写入队列）。

## 已经写进队列的字段

| 格 | 动作 | status | verdict | result | 证据截止 |
|---|---|---|---|---|---|
| `minute_intraday_momentum_payoff` | settle | failed → done | NO_EDGE_AFTER_COST | `results/minute_intraday_momentum_payoff.json` | 2026-12-02 |

## 银行卡（同一件事的第二个落点）

| 卡 | status | answered_by |
|---|---|---|
| `minute_intraday_momentum_payoff` | queued → answered | `results/minute_intraday_momentum_payoff.json` |

不关这一行的后果不是脏读而是**两个读者对同一个问题说不同的话**：补料器按银行卡的 `status` 数「手里还有几道题」，供给读者按细胞与盘上的答案数「答了几道」，于是同一时刻一边说「还有 1 道没跑」，另一边说「27 张全答了」。

## 为什么这不是记账

`bench_hub` 的取格条件就是 `status in (pending, failed)`，而 `read_verdict()` 只读 `cell['result']` 指向的文件。这个格子的 `result` 指向一张不存在的面，于是答案在盘上、队列看不见——18:14 与 18:34 两拍都已经把它重新捡起来。把它关掉省下的是一次重复烧机，不是一行台账。

## 闸（这些是拒绝的理由，不是描述）

- 竞争探针：PEER_IDLE_ALIVE（probe clean and fresh）
- 队列文件龄：690.5 秒（< 120 秒视为别的写者还开着它）
- 执行器台账龄：992.0 秒（< 180 秒视为 tick 在跑）
- 结算后自检：`verify_settled()` 会重开 `result` 指向的面，判词与队列不一致就不写。

## 口径

- 队列 `research/BENCH-QUEUE.json` sha256 `3bb563946b34…`（结算前）
- 状态词不是本面判的：`bench_cell_answer_truth.build()` 逐格判 RECORDED / ANSWER_OFF_PATH / UNRUN …，本面只执行它 `settle` 的那些行。
- `refuse` 与 `leave_alone` 一律不动：前者是「状态词与磁盘矛盾，要么补面要么降级」，后者是「真的没答」，两种都不是记账写。

