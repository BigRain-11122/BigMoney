# QA · 年份集中度门 · 十二个月界翻译（r2447 · bm-c）

**对象**：`scripts/etf_book_year_boundary.py` + `results/etf_book_year_boundary.json` + `research/ETF-BOOK-YEAR-BOUNDARY.md`
**日期**：2026-12-04 · 证据截止 2026-12-03

## 验收记录

| 项 | 判据 | 结果 |
|---|---|---|
| 自检 | `selftest` 全过 | **5/5**（划分/单调/H 判别腿 1.000 vs 0.503/四档/空序列 None） |
| 一致性 | `--check` rc0 | **CHECK OK verdict=THE_LINE_READS_THE_CALENDAR fail_n=2/12 span=2020-01-03..2026-12-03 calendar=0.7070 line=0.70** |
| H0 同一本书 | 自建 12 月界面复现已发布 `top2_share` | 0.707 vs 0.707，**diff 0.000pp** |
| 尺子单源 | 线/partial/指标 import 而非复制 | `candidate_year_gate.year_metrics` / `TOP2_SHARE_MAX`（0.7） |
| 引擎单源 | 书由既有引擎面重放 | `etf_composite_pf.build_panel` / `etf_equity_alpha.repair_flips·classify·build_score` / `etf_robust_pf.open_to_open_equity` |
| 新鲜度探针 | 不用自己判自己 | 复用 `etf_book_cohort_age.panel_last_bar_probe` + `is_stale`；读不到面板印 `PANEL TAIL UNMEASURABLE` 不当新鲜 |
| 运行成本 | 单次重放 | 54.5s（1,676 bar，换手 1.07/边） |

## 实锚读数（可用于复核）

- 12 月界（门用的那个）：0.7070 → **FAIL +0.70pp**
- 10 月界：0.7030 → FAIL +0.30pp
- 其余 10 个界：0.5511 … 0.6970（全过）
- 中位界 0.6256；最小 0.5511（6 月界）
- 仅整年口径：越线 4 个界（1 月 0.8886 / 10 月 0.7397 / 11 月 0.7635 / 12 月 0.7169）——与含 partial 口径不同步，已并排印出

## 未做/待接线（如实）

- **链腿未挂**：`Tools/s6_chain_bmc.py` 本轮未改 —— 链片（r2444 语料，pid 77088，89/457 在飞）正在写共享面，按 r1907 同树律不动共享链表；下一窗在链片收口后挂 `f_book_year_boundary`（check 走本文件的 `--check`，run 约 55s）。
- 十二个月界不是 12 次独立试验（同一条曲线的十二种切法，高度重叠）；面内 `honest` 节自带此条。
- 面板探针是 24 只大票的代理，若某天大票全停而小票印了会晚一天判过期（方向保守）。
