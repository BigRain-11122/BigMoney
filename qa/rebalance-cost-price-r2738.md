# QA · 再平衡成本重定价面（r2738）

- 面：`scripts/etf_book_rebalance_cost_price.py`
- 证据：`results/etf_book_rebalance_cost_price.json`（cutoff 2026-12-10）
- 卡：`research/ETF_BOOK_REBALANCE_COST_PRICE.md`

## 判据（本司清单）

| # | 判据 | 结果 | 证据 |
|---|---|---|---|
| 1 | 自检可复算 | **11/11 PASS** | `--selftest` |
| 2 | 重放 == 引擎（零成本） | PASS · 最大相对差 **1.11e-15** | `replay_engine_max_rel_gap_gross` |
| 3 | 重放 == 引擎（10bp） | PASS · 最大相对差 **2.22e-16** | `replay_engine_max_rel_gap_net` |
| 4 | 每臂净 ≤ 自身毛 | PASS | `check` 逐臂断言 |
| 5 | 无负成本 | PASS | `check` 逐臂断言 |
| 6 | 判词跟随判据（`run`/`check` 同源） | PASS | `check OK verdict=PUBLISHED_STILL_OPTIMISTIC_AFTER_COSTS` |
| 7 | 判据在首跑前预声明 | PASS | 脚本文件头 `Pre-declared verdict rule` |
| 8 | 未绕过引擎（只 import 不重实现） | PASS | `sources` 四件；选股/面板/成本全走 `etf_robust_pf`/`etf_composite_pf`/`etf_equity_alpha` |
| 9 | 外部互证 | PASS | 毛 11.64% 与 r2737 独立脚本逐位一致；净 10.35% 与发布净逐位一致 |
| 10 | 无未来数据 | PASS | 决策取自引擎 `diag`（决策 bar 收盘），成交在下一 bar 开盘，`entry_lag=1` |

## 自捉（写面过程中当场判负并修）

1. **L2 首版断言错**：把「单名书不该付成本」写成 `net == gross`，实跑 1.000 换手——入场费是 100% 本金不是 0。正法=断言「只付一次、恰为 1.0、净/毛 == 1−cost」。
2. **L4 首版用了哨兵函数**：`da_n < da_g + 1.0` 这种带加数的比较什么都证明不了。正法=断言「日锚换手总量 > 一次回补换手」且「该臂净 < 该臂毛」。

## 未做（如实记）

- 标量成本口径；未按名字的报价网格分名计价（另线 `etf_book_grid_floor`）。
- 仓位 40% 下的漂移；满仓/高波动参数下 9bp 会变大，未测。
- 未登记链腿/冒烟腿（本轮同批补登）。
