# QA — 梯子最后一级的入场票面（r2706）

- 面：`results/etf_book_ladder_r6_entry_ticket.json`（schema `etf-book-ladder-r6-entry-ticket/v1`）
- 脚本：`scripts/etf_book_ladder_r6_entry_ticket.py`
- 中文页：`research/ETF_BOOK_LADDER_R6_ENTRY_TICKET.md`
- 证据截止：2026-12-09（梯子自己的 evidence_cutoff）

## 判据实况

| 项 | 结果 |
|---|---|
| `selftest` | **20/20 PASS**，rc0 |
| `run` | rc0，49.3s，join=True（重推上限 22,944,113 vs 发布 22,944,115，差 2 元＝scale 六位小数舍入，容差 5 元） |
| `check` | rc0 `CHECK OK rung=6 ceiling=22,944,115 k10_bp=21.6701 verdict=R6_ENTRY_IS_A_MONTH scaling=SUBLINEAR` |
| 链腿登记 | `Tools/s6_chain_bmc.py` 新增 `etf_book_ladder_r6_entry_ticket`（check/run 对）；`--selftest` **20/20 PASS**、腿名唯一 |
| 冒烟腿 | `smoke_test.py` 新增一条（check）；`ast.parse` OK；本轮未起全量冒烟（沿用 r2705 的 889/889 全绿面） |

## 读数（证据面原文）

- 一次性票面（k=10）：**21.6701bp / 43,996.33 元**；k=5：15.8351bp / 32,149.53 元；k=20：33.3403bp / 67,689.91 元
- 买入 20,302,742.64（12 只等权，scale 0.884878），现金 2,641,372.36；最挤名字参与率 2.58%
- 平成本年化 9.57%（基线 9.62%，-0.05pp）；年度净额 2,195,751.81 vs 基线 172,414.64 → 年度多赚 2,023,337.16
- 回本：5.48 个交易日（平成本口径）→ `R6_ENTRY_IS_A_MONTH`
- 与 r2705 的 9.42M 那一级同尺：资本 2.44 倍、门票率 1.23 倍 → `SUBLINEAR`

## 诚实边界

1. 只算**进场**，不算持有：22.9M 的年度冲击（同一本书在自己的容量上重放 k 档）**未量**，是下一张面。
2. 回本用平成本年化做分母（这一级净额 − 基线净额），年度冲击落地后需重算。
3. picks/scale 取自已发布梯子第 6 级；上限重推差 2 元，属 scale 存储精度，不是另一本书。
4. 一次性票面按「全仓买入这一级」定价，不含从基线书过渡的换手；冲击模型用决策日已知 120 日成交额，不含税。
