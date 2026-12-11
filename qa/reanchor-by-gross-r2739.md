# QA — etf_book_reanchor_cost_by_gross（r2739）

- **面**：`scripts/etf_book_reanchor_cost_by_gross.py`
- **产物**：`results/etf_book_reanchor_cost_by_gross.json`
- **卡**：`research/ETF_BOOK_REANCHOR_BY_GROSS.md`
- **evidence_cutoff**：2026-12-10（与 r2738 发布面同刻）

## 闸

| 项 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_reanchor_cost_by_gross.py --selftest` | **12/12 PASS** |
| 重算 | `... run` | rc0，五档全部落面 |
| 一致性 | `... check` | **CHECK OK** verdict=REANCHOR_VALUE_IS_NOT_PROPORTIONAL rungs=5 gross 0.36..1.00 |
| 同尺互证 | 面内 `peer_crosscheck` | **COMPARED**，发布档三条净值与 r2738 差 **0.0 / 0.0 / 0.0** |

## 面内恒等式（每档都印）

1. 重放 engine 臂 == `open_to_open_equity` 曲线（毛/净），阈值 1e-9；
2. cost=0 时「每 bar 拉回」==「按决策拉回」，阈值 1e-12；
3. cost=0 漂移书 != 锚定书（三臂不是只因费用不同）；
4. free + paid == 发布 − 真书（4 位小数舍入容差 5e-4）;
5. 平均毛敞口对波动目标单调不减。

## 首跑自捉

- `check` 首版把 free/paid 的**和**按 1e-6 容差比对三个各自 4 位舍入的读数 → 五档全红。判据没错、算术没错，是**比对口径**错：印出步长本身就是 1e-4，容差必须不少于一个步长。改为 5e-4 后五档全过（r1934 族：两把尺子的刻度不同时，先对齐刻度再判红）。

## 未做（如实记）

- 本面未登记 S6 链腿与冒烟腿（竞争窗 rc=3 且自有链在飞，共享面禁改），下一干净窗补；
- 未验证「提高风险预算是否该做」——本面只回答日再锚的价值函数，不回答风险预算决策；
- 成本为标量 10bp/边，未按名分档。
