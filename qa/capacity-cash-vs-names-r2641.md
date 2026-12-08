# QA 验收 — 容量闸门缺口的现金/名字拆分（r2641）

面：`scripts/etf_book_capacity_cash_vs_names.py`
结果：`results/etf_book_capacity_cash_vs_names.json`（cutoff 2026-12-08）
研究面：`research/ETF_BOOK_CAPACITY_CASH_VS_NAMES.md`

## 六条验收

1. **自检 16/16 PASS**（`--selftest` rc0）。含四条负控：闸关→两腿恒等且缺口 0；闸远低于自身容量→仍是平账书；闸极紧→离开平账书且有现金；闸更紧不会更好（单调）。
2. **引擎恒等（不是第二条实现）**：本轮 plain 腿与 `W.run_book` 逐点 max|dev| = **0.0**（六档闸门 × 两本书）；partial 腿与 `etf_book_capacity_partial_fill.run_book_partial` 逐点 max|dev| = **0.0**。
3. **拆分闭合**：12 个格子（2 书 × 6 档）的 `log_gap_residual` 全部 **0.00e+00**；`--check` 逐个复核残差与判词是否由自己的现金占比推导（rc0）。
4. **判词是纯函数**：`CASH_DOMINANT ≥ 0.60 / NAMES_DOMINANT ≤ 0.40 / else BOTH_MATTER`，且缺口 < 0.10pp 一律 `NO_GAP`（防止把噪声印成杠杆）——三条阈值在首跑前冻结在脚本 `PREREG` 里。
5. **与 r2572 的关系如实**：保留率 0.552/0.697 对 r2572 的 0.564/0.708，差 1.2pp/1.1pp；原因是面板从 12-04 走到 12-08、名字 1,545→1,548。研究面里明确写了「同形不同数」，禁互相引用为同一读数。
6. **不改任何既有面**：本面只新增三件（脚本/结果/研究面），不触碰引擎、退出规则、成本模型、既有 results。

## 未验证（如实）

- 名字腿未把「漂移」与「省费」彻底分开（省费约 11.42pp/4.62pp 累计，方向是**减小**缺口）；
- 「同名字满仓」是算术 rescale，不代表杠杆拿得到；
- 闸门与参与率两把尺子（1% ADV 4.59M vs 5% ADV 20M）仍未统一，上钱前必须钉（r2567/r2572 遗留，本轮未动）。
