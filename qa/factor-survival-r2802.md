# QA · ETF 六因子存活表（r2802 add-only）

面 = `scripts/etf_book_factor_survival.py` + `results/etf_book_factor_survival.json`
+ `research/ETF-BOOK-FACTOR-SURVIVAL.md`。本轮竞争态 CONTENTION（r1907），**不改共享面**：
未登记链腿、未登记冒烟腿、未碰 `scripts/ceo_live_usage.py` / `Tools/s6_chain_bmc.py` / `smoke_test.py`。

## 验收记录

| 项 | 命令 | 结果 |
|---|---|---|
| 编译 | `python -m py_compile scripts/etf_book_factor_survival.py` | rc0 |
| 自检 | `... selftest` | **14/14 PASS** |
| 正式面 | `... run` | rc0，295.4s，写 `results/etf_book_factor_survival.json` |
| 轻守卫 | `... check` | rc0（面内自洽；不重推面板，避免 check 与 run 同价） |
| CMDS 白名单 | `... bogus`（未跑） | 代码路径 `main()` 返回 2，先于任何写盘（r2782） |

## 口径与判据（写入前冻结）

- IS `2020-01-01..2023-12-31` 决因子去留；OOS `2024-01-01..2026-12-11` 只做检验。
- `ALIVE_IC=0.02`、`ALIVE_T=1.64`、`FADE_T=1.0`、`IS_T=1.64`、`REPRO_TOL=0.002`、
  `REPRO_PP=3.0`、`NULL_N=30`、`NULL_SEED=20261212`、`REBAL_BARS=20`、`FORWARD=5`。
- 引擎/尺子全部 import：`etf_composite_pf.{build_score,run_next_open,metrics}`、
  `factor_ic.ic_series`、`etf_composite_pf._dedupe / drop_hollow_tail / compute_all`。

## 本轮自捕（三条，全部已修或被钉死）

1. **因子与价格来自不同对象**：首版用 `compute_all(_load_prices())`（未去重）配
   `build_panel` 的去重价格。`_dedupe` 会改变同名 stem 的取值来源，于是「因子读一只 ETF、
   价格读另一只」。症状是全窗 CAGR 6.72% vs 既有面 7.62%（差 −0.90pp，被 REPRO_PP 护栏当场拦下）。
   修法 = 两次 `compute_all`：book 池用去重 dict、ref 池用原始 dict，并加列对齐断言。
2. **面板断言写错对象**：`c not in feats_book` 把「因子名→DataFrame」的 dict 当成了列集合，
   1659 列全报缺失。修法 = 取任一因子 DataFrame 的 `.columns` 比对。
3. **OOS 口径二义**：首版只印「从 2024-01-02 重新起跑」的 3.30%，会与页面上的 12.6% 冲突。
   查清后两者都对：既有面用「全窗切片」，本轮改为**两个口径并印**并加 `phase_gap_pp`；
   自检 L14 钉死「决定只读 oos_slice，裸 cagr 不得参与判词」。

## 读数（供引用，逐字取面）

- 六因子五 ALIVE；`intraday_range` FADED（OOS t=−0.99）。
- `A_full6` OOS 切片 **12.64% / SR 1.33 / MDD −10.19%**；重起跑 **3.30%**（相位 −9.34pp）。
- `B_survivors`（五因子）OOS 切片 **5.29%**；重起跑 **−14.11%**（相位 −19.40pp）。
- `C_random` 30 种子：中位 **3.30%**、p95 **12.31%**、最大 **22.15%**；A 的 rank **0.93**。
- 复现门：全窗 **7.18% vs 7.62%**（−0.44pp，护栏 3.00pp）→ REPRODUCES。
- 源面口径：`factor_ic.json` 无 `evidence_cutoff`；两池全窗 IC 差 0.05~1.50pp →
  `source_check=SOURCE_DOES_NOT_MATCH_TODAY`（单列，不挡判词，不折进判词）。

## 未做（如实）

- 链腿/冒烟腿登记（共享面，留待无竞争窗）；
- 因子池幸存者偏差（r2730 在册，未在本面处理）；
- 20 日网格下 OOS 约 35 个独立决策，所有 t 值的有效自由度远低于名义值——本面未做块自助，只如实标注。
