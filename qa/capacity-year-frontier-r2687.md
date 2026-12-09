# QA · 承载×年门前沿面（r2687）

对象：`scripts/etf_book_capacity_year_frontier.py` · `results/etf_book_capacity_year_frontier.json` · `research/ETF_BOOK_CAPACITY_YEAR_FRONTIER.md`

## 判据与证据

| 项 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 自检 | 16 腿全过 | `python scripts/etf_book_capacity_year_frontier.py selftest` → `selftest 16/16 PASS` | PASS |
| 主运行 | 产物落盘 + 判词 | `run` → `saved ... \| verdict NO_CELL_HOLDS_BOTH_WORDS` | PASS |
| 自一致性 | 每格判词能由自己的 years 重算；throughput 等于 aum×cagr；三个宽度词能由 cells 重读 | `check` → `CHECK OK: NO_CELL_HOLDS_BOTH_WORDS \| cells 16 \| cutoff 2026-12-09`（rc0） | PASS |
| 复现门 | 两个基座格对宽带前沿的容量/CAGR 漂移在容差内 | `repro.reproduced = true`；N20_R20 容量 **13,797,450 = 13,797,450**，N35_R20 **20,808,745 = 20,808,745**，CAGR 漂移 ≤ 0.5% | PASS |
| 量尺对照 | 同一个基座格走两条测量路径（run_book 交易表 vs open_to_open_equity 权重复核）结果一致 | `control.agrees = true`；`equity_rel_drift_max = 0.0`、`capacity_rel_drift = 0.0`（容差 1e-9） | PASS |
| 零新阈值 | 容量用 `etf_capacity_frontier.capacity` 同一个函数对象；年门用 `candidate_year_gate.year_checks/verdict`；年行用 `etf_book_width_year_gate.year_rows` | 代码 import 三处；self­test L1/L2 断言三个函数是同一对象（不是复制） | PASS |
| 词面口径 | 三个宽度词全是符号检验（每一步升/降、第一档是否更差），不含人为容差 | `EVERY_DE_LEVER_STEP_LOSES_ANNUAL_PROFIT_CAPACITY` / `EVERY_DE_LEVER_STEP_CONCENTRATES_THE_YEARS` / `FIRST_DE_LEVER_STEP_COSTS_A_WORSE_YEAR_ON_THE_FLOOR_REACHING_WIDTHS` | PASS |
| 证据切点 | 顶层 `evidence_cutoff` | `2026-12-09` | PASS |
| 机制证据 | 逐年平均暴露落面（不是口径外插） | N35 VT12 `by_year`：2020 0.636 / 2022 0.881 / 2025 0.934；VT08 0.431 / 0.645 / 0.695 | PASS |

## 自捕（本轮修掉的自身缺陷）

- **“第一档”排序写反**：`width_words` 初版按 vol_target 升序排，`steps[0]` 拿到的是最深一档（8%），于是「第一档降杠杆是否让最差年更差」读到的是最深档。自检 L15 当场判负，改成基座在前、12% → 10% → 8%（降序）后复绿。若未抓住，卡片会把 -13.13 当成第一档读数。
- **零成交账本会崩**：ADV 全为 0 时 `capacity()` 对空 DataFrame 抛 KeyError；改为无记录时返回 `None`（诚实未测），自检 L5 钉死。

## 未做（诚实）

- 未跑 1% ADV 口径（本面全用 5%；1% 口径下这族参数离 20M 更远，属下一问）。
- 未剔除 2025 单年异常值重跑（那是下一个可测问题，需先冻结判据）。
- 未把新腿接进 S6 链 / 未接冒烟腿（本轮 CONTENTION，只落新增文件面；指针已留 state）。
- 不改生产配置、不改注册件、不给资本主张。
