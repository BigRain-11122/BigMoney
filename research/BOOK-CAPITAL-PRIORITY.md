# 资本优先级板（哪本书今天能拿钱）

generated 2026-12-09T16:02:37+0800 | evidence_cutoff 2026-12-09T12:24:08+0800 | 契约 book_capital_priority v1

**今天只有 etf_nobond_vt08_adopted 能拿资本，上限 1,531,131 元；被判负 3 本（cb_dual_low_top20、grid_sleeve_p1、wild_route_s1）；未测 1 本（rev_osc_std）**

今日本金上限（所有能拿钱的书合计）：**1,531,131 元**

| 书 | 资本判词 | 能拿多少（元） | 卡在哪条线 | 差多少 | 证据面 |
|---|---|---|---|---|---|
| etf_nobond_vt08_adopted | 可拿但受限 | 1,531,131 | Y4_top2_share_max | -1.19 pp | `results\etf_book_year_gate\YEAR-GATE.json` |
| rev_osc_std | 未测（不是零） | — | — | — | `results\system_v1_paper\REV-OSC-STD_paper.json` |
| cb_dual_low_top20 | 不许（跑输自己的等权） | 0 | cagr_gap_vs_own_ew_pp | +2.01 pp | `results\cb_vs_etf_same_window.json` |
| grid_sleeve_p1 | 不许（科学门全灭） | 0 | best_cell_sharpe_vs_g1_line | +0.6411 | `results\grid_sleeve_p1.json` |
| wild_route_s1 | 不许（科学门全灭） | 0 | best_cell_sharpe_vs_g1_line | +0.2913 | `results\wild_route\wild_route_s1.json` |

## 每条线要挪多远才改判

- **etf_nobond_vt08_adopted**（可拿但受限，字面判词 `CAPACITY_LIMITED`）
  - Y4_top2_share_max：现在 0.7119，线 0.7000，差 -1.19 pp（未过）｜2024+2025 carry the book; the line is a concentration ceiling
  - C1_capacity_floor_cny：现在 16,244,555，线 20,000,000，差 +18.78% of the line（未过）｜gate ruler: 5% of one-day ADV on the weakest of the five slots, not the sum
  - year_gate_admit_share_all：现在 0.2222，线 0.5000，差 +27.78 pp（未过）｜share of cut cells that ADMIT; the 50% majority line is fixed
- **rev_osc_std**：paper marks stop at 2026-10-29; no live verdict face
- **cb_dual_low_top20**（不许（跑输自己的等权），字面判词 `WEAKER_BUT_NOT_THE_SAME_THING`）
  - cagr_gap_vs_own_ew_pp：现在 5.8802，线 7.8912，差 +2.01 pp（未过）｜a book must first beat its own pool before it can ask for a tier
  - cagr_gap_vs_etf_pp：现在 -4.4178，线 0.0000，差 +4.42 pp（未过）｜head-to-head against the ETF production candidate, same window
- **grid_sleeve_p1**（不许（科学门全灭），字面判词 `SURVIVORS_0_OF_5`）
  - best_cell_sharpe_vs_g1_line：现在 0.5223，线 1.1634，差 +0.6411（未过）｜best of five instruments: 511010
- **wild_route_s1**（不许（科学门全灭），字面判词 `G1_PASS_0_OF_25`）
  - best_cell_sharpe_vs_g1_line：现在 0.2693，线 0.5606，差 +0.2913（未过）｜best of 25 cells: P09c_space_open|full|W_full|x1

## 一本书，两把容量尺（下单看哪一把）

- **etf_nobond_vt08_adopted**：`ORDER_RULER_IS_TIGHTER` 两把尺差 **10.6 倍**
  - 下单这把（1% of ADV）：**1,531,131 元** ← 本表「能拿多少」用的是它｜`results\etf_book_capacity_rule.json`
  - 闸门这把（5% of ADV）：16,244,555 元｜只管 C1 过不过，不是下单尺寸｜`results\etf_book_year_gate\YEAR-GATE.json`
  - 今天实际下的：**431,231 元**（NAV 的 43.12% · k=0.431646 · `NO_CUT_OWED`）→ `ORDER_WITHIN_CEILING`
  - 读法：把闸门那个数当本金会**高估 10.6 倍**；C1 只在问「这本书够不够大值得跑」，从没说过「你可以放这么多」。

## 诚实边界

- this face answers ordering, not size-at-risk: a CAPITAL_LIMITED book still needs its own order sheet
- two capacity rulers exist for the same book (1% of ADV for an order, 5% for the C1 gate) and they differ by 10.6x; the order ruler is the one in the money column, both are printed
- the order ruler moves with the panel, so every number here is re-read at build time and never carried over
- GRID and WILD are judged by their own frozen batches; a new batch would have to be registered before they move
- REV-OSC has no live verdict face and is printed as UNMEASURED, never as zero
