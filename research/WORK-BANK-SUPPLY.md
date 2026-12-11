generated 2026-12-12T02:37:27+08:00
evidence_cutoff 2026-12-11

银行 41 张卡 · 队列 42 格 · 已答 38 / 在飞 1 / 未取 1 / 数据阻塞 1 / 悬空 0 / 答了但证不出 0

供给判词 = 有题可取（未取 1 + 在飞 1）。

另有 6 张卡的队列格是死通道（dca_calendar_day_sensitivity, execution_line_1pct_vs_5pct, factor_family_saturation, universe_liquidity_gate_width, k_rule_vs_ticket_gap_money, floor_refresh_cadence），但它们自己的答案面在盘上，所以按已答记；这些格子需要清理或退役，否则下一轮还会有人把它读成「在飞」。

朴素读法会把 39 张已答卡读成在飞（`queued` 一旦写下就再没人翻面），差 39 张。

| 卡 | 银行状态 | 格状态 | 判词 | 完成 |
|---|---|---|---|---|
| pair_index_60d | answered | done | NO_EDGE | 2026-11-24T21:24:50 |
| pair_all10_60d | answered | done | NO_EDGE | 2026-11-24T21:25:19 |
| pair_commodity_60d | answered | done | NO_EDGE | 2026-11-24T21:25:26 |
| trend_single_IC_long | answered | done | NO_EDGE | 2026-11-24T21:25:34 |
| trend_single_AU_long | answered | done | NO_EDGE | 2026-11-24T21:25:43 |
| trend_single_T_long | answered | done | NO_EDGE | 2026-11-24T21:25:51 |
| reversal_index_5d | answered | done | NO_EDGE | 2026-11-24T21:25:59 |
| robust_ma_index | answered | done | UNSTABLE_ACROSS_PARAMS | 2026-11-24T21:27:02 |
| robust_tsmom_commodity | answered | done | UNSTABLE_ACROSS_PARAMS | 2026-11-24T21:27:12 |
| robust_donchian_index | answered | done | UNSTABLE_ACROSS_PARAMS | 2026-11-24T21:27:22 |
| census_index_futures | answered | done | CENSUS_UNPOWERED | 2026-11-24T21:29:06 |
| census_commodity | answered | done | CENSUS_SIGN_MIXED | 2026-11-24T21:29:18 |
| census_bond_futures | answered | done | CENSUS_LEANS_POSITIVE | 2026-11-24T21:33:19 |
| pair_bond_curve_60d | answered | done | NO_EDGE | 2026-11-24T21:38:47 |
| trend_single_RB_long | answered | done | NO_EDGE | 2026-11-24T21:38:47 |
| trend_single_SC_long | answered | done | NO_EDGE | 2026-11-24T21:38:47 |
| reversal_commodity_5d | answered | done | NO_EDGE | 2026-11-24T21:38:47 |
| paper_basis_timing | answered | done | TRACKING | 2026-11-24T21:43:53 |
| options_vol_premium | blocked | - | - | - |
| minute_intraday_reversal | answered | done | NO_EDGE_AFTER_COST | - |
| basis_timing_funding_impact | answered | done | ANSWERED_ELSEWHERE_BY_IDX_FUT_BASIS_FUNDING_GAP | 2026-11-30T07:37:15 |
| rebalance_day_funding | answered | - | UNDERPOWERED_GAP_BELOW_LINE | - |
| fut_cash_sawtooth_single_leg | answered | - | NO_SINGLE_LEG_EXPRESSION | - |
| sawtooth_basis_attribution | answered | - | SPREAD_ONLY (monotone with basis, permutation p=0.001, but no single leg reaches t=2) | - |
| y4_denominator_shape | answered | - | GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR | - |
| basis_timing_timing_vs_exposure | answered | - | IF +6.20% vs 1.48%（+4.72pp，移位 p=0.008）、IH +5.07% vs 1.42%（+3.65pp，p=0.056）两条腿过判；IC +3.05% vs 1.04%（+2.01pp，p=0.416）与 IM +1.01% vs -0.29%（+1.30pp，p=0.552）只是减仓，挑日子的信息量测不出来。当年过判的 IC/IM 恰是扛不住对照的两条。 | - |
| minute_intraday_momentum_payoff | answered | done | NO_EDGE_AFTER_COST | 2026-12-03T18:39:27 |
| fut_trend_volfilter | answered | done | FILTER_NO_EFFECT | 2026-12-09T04:35:20 |
| rebal10_capacity_at_capital | answered | - | ARM_UNDECIDABLE_AT_20M | - |
| card12_capacity_toll_at_floor | answered | - | - | - |
| dca_money_weighted_vs_index | answered | - | DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX | - |
| dca_calendar_day_sensitivity | answered | blocked | DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER | - |
| execution_line_1pct_vs_5pct | answered | blocked | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | - |
| return_skew_seventh_factor | answered | - | NO_GAIN | - |
| factor_family_saturation | answered | blocked | SIX_FACES_IS_FINAL | - |
| universe_liquidity_gate_width | answered | blocked | GATE_WIDTH_IS_NOT_THE_SOURCE | - |
| k_rule_vs_ticket_gap_money | answered | blocked | GAP_IS_CALIBER | - |
| floor_refresh_cadence | answered | blocked | GAP_IS_A_FORWARD_LABEL | - |
| permit_value_clock_identifiability | queued | blocked | - | - |
| premium_universe_self_feeding | answered | - | UNIVERSE_DECAY_IS_SELF_FEEDING | - |
| premium_universe_restore_check | open | - | - | - |

队列里不属于银行的格 13 个——赚钱线（基差 carry/容量/时点）全在这一侧，银行里一张都没有，所以银行答完 18 张也不等于研究面见底。

| 格 | 状态 | 判词 | 完成 |
|---|---|---|---|
| fut_trend | done | {"tsmom": "NO_EDGE", "ma_cross": "NO_EDGE_REPACKAGES_BETA", "donchian": "NO_EDGE", "reversal": "NO_EDGE", "xs_mom": "NO_EDGE"} | 2026-11-22T23:10:08 |
| bond_curve | done | {"T-TF:zrev": "NO_EDGE", "T-TF:trend": "NO_EDGE", "T-TS:zrev": "NO_EDGE", "T-TS:trend": "NO_EDGE", "TF-TS:zrev": "NO_EDGE", "TF-TS:trend": "NO_EDGE"} | 2026-11-22T23:10:26 |
| astock_lowvol | done | {"verdict": "NO_EDGE", "H5_excess_ge_2pp": false, "ann_pct": 6.12, "excess_pp": 0.93, "excess_t": 0.45} | - |
| bond_defensive | done | NO_EDGE | 2026-11-22T23:10:28 |
| revalidate | done | ALL_HOLD | 2026-12-11T12:38:58 |
| idx_fut_basis_reuse | done | {"kind": "reuse", "IC_net_carry_pp": 4.15, "IM_net_carry_pp": 5.89, "IF_net_carry_pp": 0.74, "IH_net_carry_pp": 1.74, "booked": "IC/IF/IM admitted at default cost (idx_fut_real_nav: booked)"} | - |
| cb_dual_low_reuse | done | {"verdict": "NO_EDGE", "ann_pct": 7.64, "vs_equal_weight_pp": 0.83} | - |
| astock_resid_industry_reuse | done | {"verdict": "ONE_YEAR_STORY", "ann_pct": 3.76, "ex_best_year_pct": 0.14} | - |
| basis_capacity | done | {"verdict": "CAPACITY_OK_AND_SIZED", "IC_multiple": 1754.5, "IM_multiple": 2577.5, "total_multiple": 4332.0, "annual_cny_if_10m_each_leg": 1003400} | - |
| basis_timing_size | done | {"verdict": "GO", "IC_weighted": 10.09, "IC_always_on": 2.73, "IM_weighted": 9.3, "IM_always_on": 5.63} | - |
| repo_ladder | done | {"GC001": "BASELINE_REFERENCE", "GC003": "NO_EDGE", "GC004": "NO_EDGE", "GC007": "NO_EDGE", "GC014": "NO_EDGE", "GC028": "NO_EDGE", "GC091": "NO_EDGE", "GC182": "NO_EDGE", "R-001": "NO_EDGE", "R-003": "NO_EDGE", "R-007": "NO_EDGE"} | 2026-11-23T09:39:11 |
| cb_floor | done | CLOSED_AT_POWER | 2026-11-23T09:59:42 |
| basis_timing_perm | done | {"verdict": "SIGNIFICANT", "IC_pp": 7.36, "IM_pp": 3.64, "p": 0.0, "draws": 5000} | - |
