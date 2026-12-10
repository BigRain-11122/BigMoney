# QA · 杠杆的真成本与破门点（r2726 · bm-c）

> 面：`results/etf_book_lever_cost_truth.json`（`evidence_cutoff=2026-12-10`）
> 工具：`scripts/etf_book_lever_cost_truth.py`（run / check / selftest）
> 研究面：`research/ETF-BOOK-LEVER-COST-TRUTH.md`
> 上游：`results/etf_book_concentration_levers.json`（判决留了「过门取决于成本假设」）
> × `results/etf_book_cost_tape.json` / `results/etf_spread_calibration.json`（价差是量出来的）

## 闸表

| 检查 | 判据 | 实测 | 结论 |
|---|---|---|---|
| 控制臂复现已发布书 | CAGR 差 ≤0.05 pp，且每年差 ≤0.01 pp | 11.43 vs 11.46 → 差 **0.03 pp**，年度差 **{}**（空） | PASS |
| 磁带覆盖 | 每个被定价决策成交权重覆盖 ≥60% | rebal=20: **85/85**；rebal=10: **168/169** | PASS |
| 成本口径与引擎同量纲 | 「每元钱每边」标量 | 等效成本 = Σ(|Δw|·半价差)/Σ|Δw|，与引擎 `cost` 参数同一标量 | PASS |
| 破门点为真实翻转点 | 阶梯上「最后一次 ADMIT < 第一次非 ADMIT」 | 16.33 bp 过 / 16.41 bp 不过（二分分辨率 0.08 bp） | PASS |
| 阶梯单调 | 出现「先不过后过」即非单调并须披露 | 5→40 bp 全程单调 = **True** | PASS |
| 离线自检 | 8 腿全过 | **8/8 PASS** | PASS |
| 面自检 `check` | 控制臂复现 + cutoff 在位 + 破门区间不倒置 + 有判词 | CHECK OK | PASS |

## 读数汇总

| 项 | 值 |
|---|---|
| rebal=20（对照书）实测等效成本 | **4.59 bp/边**（换手 91.05，124 个名字） |
| rebal=10（杠杆臂）实测等效成本 | **5.29 bp/边**（换手 158.90，161 个名字） |
| 同上，每名取自己 p75 的上界口径 | **7.68 bp/边** |
| 杠杆臂在实测成本上 | CAGR **13.90%** / 夏普 **1.327** / 回撤 **−9.97%** / top-2 **0.6330** / **ADMIT** |
| 破门点 | **16.33 → 16.41 bp/边** |
| 冻结的 20bp 压力测试 = 实测的 | **3.78 倍** |
| 判决 | **LEVER_SURVIVES_THE_TAPE_WITH_MARGIN**（余量 16.33/5.29 = **3.09×**） |

## 未验证（如实）

- 高低价估计是**上界读数**（`etf_spread_calibration` 实测日线读数为工具刻度的 ~2.4 倍），
  因此「实测低于破门点」是**偏保守**的结论；本面不宣称实测值等于真实报价。
- 只过了一个冻结门（`candidate_year_gate`）；容量面与人工终审未在本面做。
- 未接 S6 链腿、未接冒烟腿（本轮 `repo_write_contention` = **rc3 CONTENTION**，按 r1907 只落新增文件面）。
