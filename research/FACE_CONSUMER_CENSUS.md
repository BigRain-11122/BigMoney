# Face consumer census

evidence set: `results/**/*.json` (depth <= 2), readable against `scripts/`, `Tools/`, `docs/`, `research/`

| tier | faces | what it means |
| --- | --- | --- |
| CODE_MULTI | 998 | >=2 source files name this face |
| CODE_SINGLE | 1119 | exactly one source file names it (producer or lone reader) |
| PROSE_ONLY | 83 | only docs/research names it |
| ORPHAN | 390 | nothing names it (undated only) |
| DATED_CODE | 428 | dated snapshot, named somewhere |
| DATED_ORPHAN | 780 | dated snapshot, named nowhere |
| SCRATCH | 4925 | not a face (receipts / backups / hash scratch) |

undated faces: **2590** of 8723 (dated snapshots and scratch excluded from every verdict below)

## undated faces nothing names (390)

292 of them have no literal namesake at all (the name does not appear anywhere in source or prose, even without `.json`); 98 have their stem mentioned somewhere, which is what a runtime-composed path looks like from the outside.

52 of them carry a money-ish name: `results/e24_overlay_breath/latest-ladder20.json`、`results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-2016.json`、`results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-2018-X3.json`、`results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-2018.json`、`results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-FULL.json`、`results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-2016.json`、`results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-2018-X3.json`、`results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-2018.json`、`results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-FULL-X3.json`、`results/e33_ladder_baseline/Q3-LADDER-MEMBERSHIP-WIN-2016.json`、`results/e33_ladder_baseline/Q3-LADDER-MEMBERSHIP-WIN-2018-X3.json`、`results/e33_ladder_baseline/Q3-LADDER-MEMBERSHIP-WIN-FULL-X3.json`

- `results/e24_overlay_breath/latest-ladder20.json`  · money
- `results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-2016.json`  · money
- `results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-2018-X3.json`  · money
- `results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-2018.json`  · money
- `results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-FULL.json`  · money
- `results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-2016.json`  · money
- `results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-2018-X3.json`  · money
- `results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-2018.json`  · money
- `results/e33_ladder_baseline/Q2-LADDER-CADENCE-WIN-FULL-X3.json`  · money
- `results/e33_ladder_baseline/Q3-LADDER-MEMBERSHIP-WIN-2016.json`  · money
- `results/e33_ladder_baseline/Q3-LADDER-MEMBERSHIP-WIN-2018-X3.json`  · money
- `results/e33_ladder_baseline/Q3-LADDER-MEMBERSHIP-WIN-FULL-X3.json`  · money
- `results/fund_trio_p1_ledger_reanchor.json`  · money
- `results/idx_fut_basis_capital_ladder.json`  · money
- `results/lowamp_deep_p1/cont_LAD-EDGE-EQ_deep_base.json`  · money
- `results/lowamp_deep_p1/cont_LAD-EDGE-EQ_deep_x2.json`  · money
- `results/lowamp_deep_p1/cont_LAD-EDGE_deep_base.json`  · money
- `results/lowamp_deep_p1/cont_LAD-EDGE_deep_x2.json`  · money
- `results/lowamp_p1/cont_LA-EDGE_deep_base.json`  · money
- `results/lowamp_p1/cont_LA-EDGE_deep_x2.json`  · money
- `results/lowamp_p1/cont_LA-EDGE_legacy_base.json`  · money
- `results/lowamp_p1/cont_LA-EDGE_legacy_x2.json`  · money
- `results/lowamp_p2/cont_LA-EDGE_deep_base.json`  · money
- `results/lowamp_p2/cont_LA-EDGE_deep_x2.json`  · money
- `results/lowamp_p2/cont_LA-EDGE_legacy_base.json`  · money

## written up but never wired (83)

- `results/bench_premium_universe_restore_check.json` ← `research/BENCH-BLOCKED-CELLS-ANSWER-WITNESS.md`、`research/BENCH-CELL-SETTLE.md`
- `results/e33_ladder_baseline/Q1-LADDER-VS-510300-WIN-FULL-X3.json` ← `research/digests/DIGEST-20261021-e34-ladder-followups.md`
- `results/etf_book_capacity_carry_n12.json` ← `research/ETF_CAPACITY_WITH_CARRY.md`
- `results/etf_book_dip_entry_odds.json` ← `research/ETF_BOOK_DIP_ENTRY_ODDS.md`、`research/WORK_BANK_APPLY.md`
- `results/orders_ack_scan.bm-c.json` ← `research/R1927-BMC-SECOND-HOST-STANDDOWN.md`
- `results/qdii_premium_watch.json` ← `research/HANDOVER.md`、`research/memory-archive/202611.md`
- `results/trial_labor_w18/w18_judge_ledger_reanchor_r902.json` ← `research/HANDOVER.md`、`research/TRIAL_LABOR_W18_PREREG.md`
- `results/astock_resid_veto_coverage_negctl.json` ← `research/RESID-VETO-COVERAGE-GATE.md`
- `results/bench_census_index_futures.json` ← `research/BENCH-VERDICT-BOOK.md`、`research/BENCH_COST_STAMP_CENSUS.md`
- `results/bench_fut_trend_volfilter.json` ← `research/BENCH-VERDICT-BOOK.md`
- `results/bench_pair_bond_curve_60d.json` ← `research/BENCH-VERDICT-BOOK.md`、`research/BENCH_COST_STAMP_CENSUS.md`
- `results/bench_pair_commodity_60d.json` ← `research/BENCH-VERDICT-BOOK.md`、`research/BENCH_COST_STAMP_CENSUS.md`
- `results/bench_permit_value_clock_identifiability.json` ← `research/BENCH-BLOCKED-CELLS-ANSWER-WITNESS.md`、`research/BENCH-CELL-SETTLE.md`
- `results/bench_reversal_commodity_5d.json` ← `research/BENCH-VERDICT-BOOK.md`、`research/BENCH_COST_STAMP_CENSUS.md`
- `results/bench_reversal_index_5d.json` ← `research/BENCH-VERDICT-BOOK.md`、`research/BENCH_COST_STAMP_CENSUS.md`

## named by exactly one source file (1119, 92 money-ish)

One file naming a face is not a consumer: it is usually the producer. These are the first place to look when asking "is this number read?"

- `results/astock_veto_hedge_instrument.json` ← `scripts/astock_veto_hedge_instrument.py`
- `results/astock_veto_hedge_resize.json` ← `scripts/astock_veto_hedge_resize.py`
- `results/astock_veto_hedge_stability.json` ← `scripts/astock_veto_hedge_stability.py`
- `results/astock_veto_hedge_wait_ladder.json` ← `scripts/astock_veto_hedge_wait_ladder.py`
- `results/bench_ah_premium.json` ← `scripts/bench_ah_premium.py`
- `results/bench_excess_paired_test.json` ← `scripts/bench_excess_paired_test.py`
- `results/bench_ledger_donchian_exposure.json` ← `scripts/bench_ledger_donchian_exposure.py`
- `results/book_capital_priority.json` ← `scripts/book_capital_priority.py`
- `results/capital_placement_rent_audit.json` ← `scripts/capital_placement_rent_audit.py`
- `results/capital_substitution_edge.json` ← `scripts/capital_substitution_edge.py`
- `results/capital_two_legs_risk.json` ← `scripts/capital_two_legs_risk.py`
- `results/carry_entry_window_yield.json` ← `scripts/carry_entry_window_yield.py`
- `results/carry_im_same_rule.json` ← `scripts/carry_im_same_rule.py`
- `results/carry_three_lines_common_window.json` ← `scripts/carry_three_lines_common_window.py`
- `results/cash_shelf_total_return_audit.json` ← `scripts/cash_shelf_total_return_audit.py`

`generated` 2026-12-27T15:24:15+08:00 · every count above is a face count, not a read count.
