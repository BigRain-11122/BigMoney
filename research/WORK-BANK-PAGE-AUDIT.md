# 作业银行 vs 已发布研究页的对账

generated 2026-11-30T01:26:51+08:00 | 银行 20 条 | answered=17 · blocked=2 · live=1

**判词 SUPPLY_RED_IS_REAL_BUT_BANK_STALE**

The red's conclusion holds -- there is no unanswered question left -- but its stated reason is wrong: 17 row(s) were written and answered, then never flipped off queued. Flipping them does NOT turn the red green (no row becomes open); it only makes the bank readable. The red clears when card #21 is written and passes the power precheck.

判据：一条题只有在自己的研究页存在、页里点名 cell id、并印出 cutoff+判决词时才算答过；
只有页没有判决词的是草稿，不算答；银行里的 status 字段不参与判读，只用来标出「该翻没翻」的行。

| 题 | 银行状态 | 判读 | 判决 | cutoff | 结果件 | 单位边际目标 |
|---|---|---|---|---|---|---|
| pair_index_60d [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_pair_index_60d.json | 3.0pp |
| pair_all10_60d [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_pair_all10_60d.json | 3.0pp |
| pair_commodity_60d [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_pair_commodity_60d.json | 3.0pp |
| trend_single_IC_long [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_IC_long.json | 5.0pp |
| trend_single_AU_long [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_AU_long.json | 5.0pp |
| trend_single_T_long [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_T_long.json | 3.0pp |
| reversal_index_5d [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_reversal_index_5d.json | 3.0pp |
| robust_ma_index [stale] | queued | answered | UNSTABLE_ACROSS_PARAMS | 2026-11-26 | results/bench_robust_ma_index.json | 5.0pp |
| robust_tsmom_commodity [stale] | queued | answered | UNSTABLE_ACROSS_PARAMS | 2026-11-26 | results/bench_robust_tsmom_commodity.json | 5.0pp |
| robust_donchian_index [stale] | queued | answered | UNSTABLE_ACROSS_PARAMS | 2026-11-26 | results/bench_robust_donchian_index.json | 5.0pp |
| census_index_futures [stale] | queued | answered | CENSUS_UNPOWERED | 2026-11-26 | results/bench_census_index_futures.json | 5.0pp |
| census_commodity [stale] | queued | answered | CENSUS_LEANS_POSITIVE | 2026-11-26 | results/bench_census_commodity.json | 5.0pp |
| census_bond_futures [stale] | queued | answered | CENSUS_LEANS_POSITIVE | 2026-11-26 | results/bench_census_bond_futures.json | 5.0pp |
| pair_bond_curve_60d [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_pair_bond_curve_60d.json | 3.0pp |
| trend_single_RB_long [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_RB_long.json | 5.0pp |
| trend_single_SC_long [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_SC_long.json | 5.0pp |
| reversal_commodity_5d [stale] | queued | answered | NO_EDGE | 2026-11-26 | results/bench_reversal_commodity_5d.json | 3.0pp |
| paper_basis_timing | queued | live | — | — | — | 5.0pp |
| options_vol_premium | blocked | blocked | — | — | — | — |
| minute_intraday_reversal | blocked | blocked | — | — | — | — |

## 该翻没翻的行

- `pair_index_60d` 读 queued，但 research/BENCH-PAIR_INDEX_60D.md 已印 NO_EDGE（cutoff 2026-11-26）
- `pair_all10_60d` 读 queued，但 research/BENCH-PAIR_ALL10_60D.md 已印 NO_EDGE（cutoff 2026-11-26）
- `pair_commodity_60d` 读 queued，但 research/BENCH-PAIR_COMMODITY_60D.md 已印 NO_EDGE（cutoff 2026-11-26）
- `trend_single_IC_long` 读 queued，但 research/BENCH-TREND_SINGLE_IC_LONG.md 已印 NO_EDGE（cutoff 2026-11-26）
- `trend_single_AU_long` 读 queued，但 research/BENCH-TREND_SINGLE_AU_LONG.md 已印 NO_EDGE（cutoff 2026-11-26）
- `trend_single_T_long` 读 queued，但 research/BENCH-TREND_SINGLE_T_LONG.md 已印 NO_EDGE（cutoff 2026-11-26）
- `reversal_index_5d` 读 queued，但 research/BENCH-REVERSAL_INDEX_5D.md 已印 NO_EDGE（cutoff 2026-11-26）
- `robust_ma_index` 读 queued，但 research/BENCH-ROBUST_MA_INDEX.md 已印 UNSTABLE_ACROSS_PARAMS（cutoff 2026-11-26）
- `robust_tsmom_commodity` 读 queued，但 research/BENCH-ROBUST_TSMOM_COMMODITY.md 已印 UNSTABLE_ACROSS_PARAMS（cutoff 2026-11-26）
- `robust_donchian_index` 读 queued，但 research/BENCH-ROBUST_DONCHIAN_INDEX.md 已印 UNSTABLE_ACROSS_PARAMS（cutoff 2026-11-26）
- `census_index_futures` 读 queued，但 research/BENCH-CENSUS_INDEX_FUTURES.md 已印 CENSUS_UNPOWERED（cutoff 2026-11-26）
- `census_commodity` 读 queued，但 research/BENCH-CENSUS_COMMODITY.md 已印 CENSUS_LEANS_POSITIVE（cutoff 2026-11-26）
- `census_bond_futures` 读 queued，但 research/BENCH-CENSUS_BOND_FUTURES.md 已印 CENSUS_LEANS_POSITIVE（cutoff 2026-11-26）
- `pair_bond_curve_60d` 读 queued，但 research/BENCH-PAIR_BOND_CURVE_60D.md 已印 NO_EDGE（cutoff 2026-11-26）
- `trend_single_RB_long` 读 queued，但 research/BENCH-TREND_SINGLE_RB_LONG.md 已印 NO_EDGE（cutoff 2026-11-26）
- `trend_single_SC_long` 读 queued，但 research/BENCH-TREND_SINGLE_SC_LONG.md 已印 NO_EDGE（cutoff 2026-11-26）
- `reversal_commodity_5d` 读 queued，但 research/BENCH-REVERSAL_COMMODITY_5D.md 已印 NO_EDGE（cutoff 2026-11-26）

## 有判据但还没页面（可跑）

- 无
