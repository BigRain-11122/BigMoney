# 作业银行 vs 已发布研究页的对账

generated 2026-12-02T11:42:46+08:00 | 银行 24 条 | answered=18 · blocked=2 · live=1 · unrun=3

**判词 SUPPLY_RED_IS_REAL_WITH_RUNNABLE_BACKLOG**

3 question(s) have criteria but no page yet -- run them before writing card #21.

判据：一条题只有在自己的研究页存在、页里点名 cell id、并印出 cutoff+判决词时才算答过；
只有页没有判决词的是草稿，不算答；银行里的 status 字段不参与判读，只用来标出「该翻没翻」的行。

| 题 | 银行状态 | 判读 | 判决 | cutoff | 结果件 | 单位边际目标 |
|---|---|---|---|---|---|---|
| pair_index_60d | answered | answered | NO_EDGE | 2026-11-26 | results/bench_pair_index_60d.json | 3.0pp |
| pair_all10_60d | answered | answered | NO_EDGE | 2026-11-26 | results/bench_pair_all10_60d.json | 3.0pp |
| pair_commodity_60d | answered | answered | NO_EDGE | 2026-11-26 | results/bench_pair_commodity_60d.json | 3.0pp |
| trend_single_IC_long | answered | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_IC_long.json | 5.0pp |
| trend_single_AU_long | answered | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_AU_long.json | 5.0pp |
| trend_single_T_long | answered | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_T_long.json | 3.0pp |
| reversal_index_5d | answered | answered | NO_EDGE | 2026-11-26 | results/bench_reversal_index_5d.json | 3.0pp |
| robust_ma_index | answered | answered | UNSTABLE_ACROSS_PARAMS | 2026-11-26 | results/bench_robust_ma_index.json | 5.0pp |
| robust_tsmom_commodity | answered | answered | UNSTABLE_ACROSS_PARAMS | 2026-11-26 | results/bench_robust_tsmom_commodity.json | 5.0pp |
| robust_donchian_index | answered | answered | UNSTABLE_ACROSS_PARAMS | 2026-11-26 | results/bench_robust_donchian_index.json | 5.0pp |
| census_index_futures | answered | answered | CENSUS_UNPOWERED | 2026-11-26 | results/bench_census_index_futures.json | 5.0pp |
| census_commodity | answered | answered | CENSUS_LEANS_POSITIVE | 2026-11-26 | results/bench_census_commodity.json | 5.0pp |
| census_bond_futures | answered | answered | CENSUS_LEANS_POSITIVE | 2026-11-26 | results/bench_census_bond_futures.json | 5.0pp |
| pair_bond_curve_60d | answered | answered | NO_EDGE | 2026-11-26 | results/bench_pair_bond_curve_60d.json | 3.0pp |
| trend_single_RB_long | answered | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_RB_long.json | 5.0pp |
| trend_single_SC_long | answered | answered | NO_EDGE | 2026-11-26 | results/bench_trend_single_SC_long.json | 5.0pp |
| reversal_commodity_5d | answered | answered | NO_EDGE | 2026-11-26 | results/bench_reversal_commodity_5d.json | 3.0pp |
| paper_basis_timing | queued | live | — | — | — | 5.0pp |
| options_vol_premium | blocked | blocked | — | — | — | — |
| minute_intraday_reversal | blocked | blocked | — | — | — | — |
| basis_timing_funding_impact | answered | answered | GO_SURVIVES_THE_TWO_COSTS | 2026-11-27 | results/idx_fut_basis_funding_gap.json | 5.0pp |
| rebalance_day_funding | answered | unrun | — | — | — | 1.0pp |
| fut_cash_sawtooth_single_leg | answered | unrun | — | — | — | 3.0pp |
| sawtooth_basis_attribution | queued | unrun | — | — | — | 4.0pp |

## 该翻没翻的行

- 无

## 有判据但还没页面（可跑）

- `rebalance_day_funding`：no research page at research/BENCH-REBALANCE_DAY_FUNDING.md
- `fut_cash_sawtooth_single_leg`：no research page at research/BENCH-FUT_CASH_SAWTOOTH_SINGLE_LEG.md
- `sawtooth_basis_attribution`：no research page at research/BENCH-SAWTOOTH_BASIS_ATTRIBUTION.md
