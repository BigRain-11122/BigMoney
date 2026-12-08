# 隔夜差：同一根 bar 上，这页动了哪些数（r1761）

- 比较：`LIVE-BOOK-20261207.json` → `LIVE-BOOK-20261208.json`
- 价格依据：2026-12-08（前一天 2026-12-07）｜数据截止：2026-12-08（前一天 2026-12-07）
- 判决：**DATA_ADVANCED**

## 一句话
两天**不是同一根 bar**（2026-12-07 → 2026-12-08），数据推进了，先分不清“数据动”和“口径动”；这一面在数据日推进的隔夜不给任何指控，只记录 **225** 个位移与 **21** 个新增叶子。

## 动的数（全部 225 个）

| 数字 | 昨天 | 今天 | 判读 | 依据 |
|---|---|---|---|---|
| `/admission/capacity_cny` | 38114546.0 | 32543371.0 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/gap_pp` | 3.22 | 3.17 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag0_cagr_pct` | 11.32 | 11.37 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag0_pct` | 71.45 | 71.19 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag1_cagr_pct` | 10.3 | 10.34 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag1_pct` | 74.67 | 74.36 | DATA_ADVANCED |  |
| `/admission/margin_to_line` | -0.0145 | -0.0119 | DATA_ADVANCED |  |
| `/admission/prior/top2_share` | 0.7066 | 0.7145 | DATA_ADVANCED |  |
| `/admission/reads/cagr_after_cost_pct` | 11.32 | 11.37 | DATA_ADVANCED |  |
| `/admission/reads/capacity_by_capital/10M/impact_pct_of_adv` | 2.0266 | 3.078 | DATA_ADVANCED |  |
| `/admission/reads/capacity_by_capital/1M/impact_pct_of_adv` | 0.2027 | 0.3078 | DATA_ADVANCED |  |
| `/admission/reads/oos_sharpe` | 1.7191 | 1.7277 | DATA_ADVANCED |  |
| `/admission/top2_share` | 0.7145 | 0.7119 | DATA_ADVANCED |  |
| `/admission/worst` | 0.2734 | 0.5737 | DATA_ADVANCED |  |
| `/ahead_day_weight/n_ahead` | 0 | 1 | DATA_ADVANCED |  |
| `/ahead_day_weight/n_all_identical` | 0 | 1 | DATA_ADVANCED |  |
| `/ahead_day_weight/one_book_day/n_shared_leaves` | 30615 | 28453 | DATA_ADVANCED |  |
| `/authority/owner_silent_h` | 472.1 | 478.5 | CLOCK |  |
| `/backtest_band/12 名·8% 波动目标（生产卡片口径）/full/cagr_pct` | 9.46 | 9.52 | DATA_ADVANCED |  |
| `/backtest_band/12 名·8% 波动目标（生产卡片口径）/oos/cagr_pct` | 17.17 | 17.32 | DATA_ADVANCED |  |
| `/backtest_band/12 名·8% 波动目标（生产卡片口径）/oos/sharpe` | 1.62 | 1.64 | DATA_ADVANCED |  |
| `/backtest_band/5 名·beta 覆盖/full/cagr_pct` | 15.63 | 15.69 | DATA_ADVANCED |  |
| `/backtest_band/5 名·beta 覆盖/oos/cagr_pct` | 22.12 | 22.24 | DATA_ADVANCED |  |
| `/book_amount_cny` | 431161.5 | 431230.7 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_max_cny` | 5322552.56 | 3250851.91 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_median_cny` | 4904684.38 | 2895845.55 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_min_cny` | 4499629.58 | 2136619.21 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_where_at_line_today_cny` | 4934481.85 | 3248911.03 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/0` | 0.1879 | 0.3076 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/1` | 0.1895 | 0.3076 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/10` | 0.206 | 0.3217 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/11` | 0.2062 | 0.3224 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/12` | 0.2091 | 0.3284 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/13` | 0.2099 | 0.3395 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/14` | 0.2119 | 0.3446 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/15` | 0.2128 | 0.3453 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/16` | 0.2137 | 0.346 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/17` | 0.2145 | 0.3477 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/18` | 0.2152 | 0.3525 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/19` | 0.2166 | 0.3584 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/2` | 0.1918 | 0.3078 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/20` | 0.2186 | 0.3663 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/21` | 0.2188 | 0.3715 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/22` | 0.2206 | 0.3767 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/23` | 0.2222 | 0.3848 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/3` | 0.1992 | 0.3078 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/4` | 0.2025 | 0.308 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/5` | 0.2027 | 0.3096 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/6` | 0.2033 | 0.3143 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/7` | 0.2039 | 0.3174 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/8` | 0.2042 | 0.319 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/9` | 0.2049 | 0.3207 | DATA_ADVANCED |  |
| `/capacity_edge/summary/gap_to_lens_cny` | -3934481.85 | -2248911.03 | DATA_ADVANCED |  |
| `/capacity_edge/summary/n_distinct_readings` | 24 | 40 | DATA_ADVANCED |  |
| `/capacity_edge/summary/reading_best_pct` | 0.1879 | 0.3076 | DATA_ADVANCED |  |
| `/capacity_edge/summary/reading_today_pct` | 0.2027 | 0.3078 | DATA_ADVANCED |  |
| `/capacity_edge/summary/reading_worst_pct` | 0.2222 | 0.468 | DATA_ADVANCED |  |
| `/capacity_ticket/one_lot_floor_cny` | 14744.06 | 14894.46 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/0/capital_cny` | 5322552.56 | 3250851.91 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/0/floor_cny` | 14744.06 | 14894.46 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/0/residual_pct_nav` | 0.0343 | 0.033 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/0/traded_amount_cny` | 4839569.2 | 2955903.5 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/1/capital_cny` | 4904684.38 | 2895845.55 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/1/floor_cny` | 14744.06 | 14894.46 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/1/residual_pct_nav` | 0.0304 | 0.0329 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/1/traded_amount_cny` | 4459809.1 | 2633109.6 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/2/capital_cny` | 4499629.58 | 2136619.21 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/2/floor_cny` | 14744.06 | 14894.46 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/2/residual_pct_nav` | 0.0249 | 0.0646 | DATA_ADVANCED |  |
| `/capacity_ticket/rungs/2/traded_amount_cny` | 4091743.9 | 1942087.7 | DATA_ADVANCED |  |
| `/capacity_ticket/shortfall_to_typical_cny` | -4889940.32 | -2880951.09 | DATA_ADVANCED |  |
| `/cash_amount_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/cash_caliber/commission_share_pct` | 37.28 | 32.82 | DATA_ADVANCED |  |
| `/cash_caliber/quote_pct` | 1.105 | 1.015 | DATA_ADVANCED |  |
| `/cash_caliber/rate_diff_bp` | -90.759 | -99.759 | DATA_ADVANCED |  |
| `/cash_caliber/total_bp` | -66.11 | -75.11 | DATA_ADVANCED |  |
| `/cash_handshake/cash_amount_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/cash_ladder/cash_amount_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_realized_1y` | 7387.0 | 7386.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_spot` | 5774.0 | 5773.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_realized_1y` | 6379.0 | 6378.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_spot` | 6542.0 | 6541.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_realized_1y` | 8113.0 | 8112.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_spot` | 7338.0 | 7337.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/3/annual_cny_realized_1y` | 8124.0 | 8123.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/3/annual_cny_spot` | 7423.0 | 7422.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/4/annual_cny_realized_1y` | 8364.0 | 8363.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/4/annual_cny_spot` | 7452.0 | 7451.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_realized_1y` | 8255.0 | 8254.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_spot` | 7480.0 | 7479.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/annual_cny` | 10046.0 | 10045.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/gap_vs_spot_cny` | -4273.0 | -4272.0 | DATA_ADVANCED |  |
| `/cash_money/block/cash_amount_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/cash_money/block/fee_cny_per_year` | 1377.0 | 1382.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/annual_cny` | 7642.0 | 7641.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/net_annual_cny` | 6265.0 | 6259.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/net_pct` | 1.1014 | 1.1004 | DATA_ADVANCED |  |
| `/cash_money/block/rolls_per_year` | 242 | 243 | DATA_ADVANCED |  |
| `/cash_money/block/spot/annual_cny` | 5774.0 | 5773.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/net_annual_cny` | 4397.0 | 4391.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/net_pct` | 0.773 | 0.772 | DATA_ADVANCED |  |
| `/cash_money/block/spread_vs_window_cny` | -6026.0 | -6021.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/annual_cny` | 11800.0 | 11794.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_annual_cny` | 10423.0 | 10412.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_pct` | 1.8324 | 1.8306 | DATA_ADVANCED |  |
| `/cash_money/block/window/pct` | 2.0744 | 2.0736 | DATA_ADVANCED |  |
| `/cash_money/forward/cash_amount_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/cash_yield/annual_cny` | 5774.0 | 5773.0 | DATA_ADVANCED |  |
| `/excess_pp` | 9.21 | 9.3 | DATA_ADVANCED |  |
| `/fleet/rows/0/age_h` | 471.15 | 477.38 | CLOCK |  |
| `/fleet/rows/1/age_h` | 934.32 | 940.54 | CLOCK |  |
| `/fleet/rows/2/age_h` | 0.44 | 0.21 | CLOCK |  |
| `/futures_ladder/declared/cash_rate_pct` | 1.323 | 1.322 | DATA_ADVANCED |  |
| `/futures_ladder/rows/0/net_pct_of_capital` | 2.23 | 2.22 | DATA_ADVANCED |  |
| `/futures_ladder/rows/0/net_pct_of_capital_by_mask/published` | 2.23 | 2.22 | DATA_ADVANCED |  |
| `/futures_sleeve/book/ann_compound_pct` | 11.417 | 11.458 | DATA_ADVANCED |  |
| `/futures_sleeve/book/sharpe` | 1.099 | 1.103 | DATA_ADVANCED |  |
| `/idle_cash/arm_gap/cagr_with_pct` | -2.26 | -2.18 | DATA_ADVANCED |  |
| `/idle_cash/arm_gap/cagr_without_pct` | -2.24 | -2.17 | DATA_ADVANCED |  |
| `/idle_cash/arm_gap/sharpe_with` | -0.244 | -0.238 | DATA_ADVANCED |  |
| `/idle_cash/arms/as_coded/cagr_with_pct` | 11.91 | 11.95 | DATA_ADVANCED |  |
| `/idle_cash/arms/as_coded/cagr_without_pct` | 11.32 | 11.37 | DATA_ADVANCED |  |
| `/idle_cash/arms/as_coded/sharpe_with` | 1.169 | 1.173 | DATA_ADVANCED |  |
| `/idle_cash/arms/declared/cagr_with_pct` | 9.65 | 9.77 | DATA_ADVANCED |  |
| `/idle_cash/arms/declared/cagr_without_pct` | 9.08 | 9.2 | DATA_ADVANCED |  |
| `/idle_cash/arms/declared/sharpe_with` | 0.925 | 0.935 | DATA_ADVANCED |  |
| `/idle_cash/bars` | 1678 | 1679 | DATA_ADVANCED |  |
| `/idle_cash/bars_with_cash` | 1418 | 1419 | DATA_ADVANCED |  |
| `/idle_cash/cagr_with_pct` | 11.91 | 11.95 | DATA_ADVANCED |  |
| `/idle_cash/cagr_without_pct` | 11.32 | 11.37 | DATA_ADVANCED |  |
| `/idle_cash/cny_per_year_on_1m` | 5900.0 | 5800.0 | DATA_ADVANCED |  |
| `/idle_cash/gain_pp` | 0.59 | 0.58 | DATA_ADVANCED |  |
| `/idle_cash/idle_share_mean` | 0.3035 | 0.3034 | DATA_ADVANCED |  |
| `/idle_cash/sharpe_with` | 1.169 | 1.173 | DATA_ADVANCED |  |
| `/idle_cash/sharpe_without` | 1.117 | 1.121 | DATA_ADVANCED |  |
| `/lot_floor/etf_shares_at_1m/510050` | 0.000288 | 0.000289 | DATA_ADVANCED |  |
| `/lot_floor/etf_shares_at_1m/510300` | 0.000406 | 0.000409 | DATA_ADVANCED |  |
| `/lot_floor/etf_shares_at_1m/510500` | 0.000638 | 0.000656 | DATA_ADVANCED |  |
| `/lot_floor/etf_shares_at_1m/512100` | 0.000243 | 0.000251 | DATA_ADVANCED |  |
| `/lot_floor/etf_shares_at_1m/588000` | 0.00014 | 0.000145 | DATA_ADVANCED |  |
| `/money_cny/benchmark_annual_cny` | 27300.0 | 27700.0 | DATA_ADVANCED |  |
| `/money_cny/excess_annual_cny` | 92100.0 | 93000.0 | DATA_ADVANCED |  |
| `/money_cny/expected_annual_cny` | 119400.0 | 120700.0 | DATA_ADVANCED |  |
| `/next_decision_bars` | 2 | 1 | DATA_ADVANCED |  |
| `/order/0/amount_cny` | 86275.2 | 86233.0 | DATA_ADVANCED |  |
| `/order/0/lots` | 688 | 679 | DATA_ADVANCED |  |
| `/order/0/price` | 1.254 | 1.27 | DATA_ADVANCED |  |
| `/order/0/shares` | 68800 | 67900 | DATA_ADVANCED |  |
| `/order/1/amount_cny` | 86300.5 | 86273.2 | DATA_ADVANCED |  |
| `/order/1/lots` | 715 | 706 | DATA_ADVANCED |  |
| `/order/1/price` | 1.207 | 1.222 | DATA_ADVANCED |  |
| `/order/1/shares` | 71500 | 70600 | DATA_ADVANCED |  |
| `/order/2/amount_cny` | 86141.0 | 86136.9 | DATA_ADVANCED |  |
| `/order/2/lots` | 451 | 447 | DATA_ADVANCED |  |
| `/order/2/price` | 1.91 | 1.927 | DATA_ADVANCED |  |
| `/order/2/shares` | 45100 | 44700 | DATA_ADVANCED |  |
| `/order/3/amount_cny` | 86247.0 | 86301.0 | DATA_ADVANCED |  |
| `/order/3/lots` | 777 | 774 | DATA_ADVANCED |  |
| `/order/3/price` | 1.11 | 1.115 | DATA_ADVANCED |  |
| `/order/3/shares` | 77700 | 77400 | DATA_ADVANCED |  |
| `/order/4/amount_cny` | 86197.8 | 86286.6 | DATA_ADVANCED |  |
| `/order/4/lots` | 514 | 513 | DATA_ADVANCED |  |
| `/order/4/price` | 1.677 | 1.682 | DATA_ADVANCED |  |
| `/order/4/shares` | 51400 | 51300 | DATA_ADVANCED |  |
| `/permission/allowed_cny` | 431161.0 | 431231.0 | DATA_ADVANCED |  |
| `/permission/ordered_cny` | 431161.5 | 431230.7 | DATA_ADVANCED |  |
| `/positions/engine_book/divergence/book_k` | 0.431161 | 0.431231 | DATA_ADVANCED |  |
| `/positions/engine_book/divergence/k_gap` | 0.025469 | 0.025399 | DATA_ADVANCED |  |
| `/positions/engine_book/divergence/notional_gap_cny` | 25469.0 | 25399.0 | DATA_ADVANCED |  |
| `/positions/engine_book/tail/nav_units` | 1.45397594 | 1.45951825 | DATA_ADVANCED |  |
| `/positions/engine_book/tail/rf` | 9.082e-05 | 2.781e-05 | DATA_ADVANCED |  |
| `/positions/ledger_row/cash_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/0/amount_cny` | 86197.8 | 86286.6 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/0/lots` | 514 | 513 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/0/price` | 1.677 | 1.682 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/1/amount_cny` | 86141.0 | 86136.9 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/1/lots` | 451 | 447 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/1/price` | 1.91 | 1.927 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/2/amount_cny` | 86275.2 | 86233.0 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/2/lots` | 688 | 679 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/2/price` | 1.254 | 1.27 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/3/amount_cny` | 86300.5 | 86273.2 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/3/lots` | 715 | 706 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/3/price` | 1.207 | 1.222 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/4/amount_cny` | 86247.0 | 86301.0 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/4/lots` | 777 | 774 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/4/price` | 1.11 | 1.115 | DATA_ADVANCED |  |
| `/positions/ledger_row/k` | 0.431161 | 0.431231 | DATA_ADVANCED |  |
| `/positions/ledger_row/risk_book_cny` | 431161.5 | 431230.7 | DATA_ADVANCED |  |
| `/positions/next_order_base/cash_cny` | 568838.5 | 568769.3 | DATA_ADVANCED |  |
| `/positions/next_order_base/risk_book_cny` | 431161.5 | 431230.7 | DATA_ADVANCED |  |
| `/positions/replay/cash_interest_cny` | 548.75 | 530.51 | DATA_ADVANCED |  |
| `/positions/replay/legs_first_bar` | 445071.8 | 440926.8 | DATA_ADVANCED |  |
| `/positions/replay/legs_last_bar` | 431161.5 | 431230.7 | DATA_ADVANCED |  |
| `/positions/replay/legs_ret` | -0.03125406 | -0.02199027 | DATA_ADVANCED |  |
| `/positions/replay/rf_missing_bars` | 0 | 1 | DATA_ADVANCED |  |
| `/roster_audit/local_copies/0/declared_n` | 210 | 211 | DATA_ADVANCED |  |
| `/same_beta_benchmark/bars` | 709 | 710 | DATA_ADVANCED |  |
| `/same_beta_benchmark/cagr` | 0.0273 | 0.0277 | DATA_ADVANCED |  |
| `/same_beta_benchmark/sharpe` | 0.716 | 0.727 | DATA_ADVANCED |  |
| `/same_beta_benchmark/vol` | 0.0381 | 0.038 | DATA_ADVANCED |  |
| `/sibling_gap/immaterial_gain_cny` | 110.8 | 38.7 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/0/live_alternatives` | 4 | 3 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/0/same_label_tickers` | 5 | 4 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/1/live_alternatives` | 1 | 0 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/1/same_label_tickers` | 3 | 0 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/3/same_label_tickers` | 1 | 0 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/4/same_label_tickers` | 1 | 0 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/amount_cny` | 86262.9 | 86275.2 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/gap_today_pp` | 0.1278 | 0.0448 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/half_split_mean_pp/0` | -38.5205 | -38.6035 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/half_split_mean_pp/1` | -0.6603 | -0.7433 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/last_year_mean_pp` | -1.9377 | -2.0207 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/max_pp` | 7.2347 | 7.1517 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/mean_pp` | -19.5779 | -19.6609 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/median_pp` | -4.4569 | -4.5399 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/min_pp` | -187.5722 | -187.6552 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/nav_base_offset_pp` | 28.9066 | 28.9896 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/share_days_positive` | 0.1966 | 0.1913 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/today_gap_pp` | 0.1278 | 0.0448 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/today_gain_cny` | 110.8 | 38.7 | DATA_ADVANCED |  |
| `/stress/n_days` | 5296 | 5297 | DATA_ADVANCED |  |
| `/ticket_book/bars` | 709 | 710 | DATA_ADVANCED |  |
| `/ticket_book/cagr` | 0.1194 | 0.1207 | DATA_ADVANCED |  |
| `/ticket_book/sharpe` | 1.628 | 1.646 | DATA_ADVANCED |  |

## 今天没有了的数（56 个，列前 40）

- `/sibling_gap/label_family/1/gap_median_pp`
- `/underwater/bars`
- `/underwater/config/cost_bp_per_side`
- `/underwater/config/n_hold`
- `/underwater/config/rebal`
- `/underwater/config/vol_target`
- `/underwater/control/delta_cagr`
- `/underwater/control/delta_maxdd`
- `/underwater/control/published/cagr`
- `/underwater/control/published/maxdd`
- `/underwater/control/published/published_bar_note/columns`
- `/underwater/control/published/published_bar_note/flip_prints`
- `/underwater/control/published/published_bar_note/flip_thr`
- `/underwater/control/published/published_bar_note/panel_digest/amount_columns`
- `/underwater/control/published/published_bar_note/panel_digest/columns`
- `/underwater/control/published/published_bar_note/panel_digest/dates`
- `/underwater/control/published/published_bar_note/symbols_with_a_flip`
- `/underwater/control/recomputed/cagr`
- `/underwater/control/recomputed/maxdd`
- `/underwater/control/tol`
- `/underwater/forward/1y/entries`
- `/underwater/forward/1y/min`
- `/underwater/forward/1y/p5`
- `/underwater/forward/1y/p50`
- `/underwater/forward/1y/share_negative`
- `/underwater/forward/1y/skipped_no_full_horizon`
- `/underwater/forward/1y/worst_entry/annualised`
- `/underwater/forward/2y/entries`
- `/underwater/forward/2y/min`
- `/underwater/forward/2y/p5`
- `/underwater/forward/2y/p50`
- `/underwater/forward/2y/share_negative`
- `/underwater/forward/2y/skipped_no_full_horizon`
- `/underwater/forward/2y/worst_entry/annualised`
- `/underwater/forward/3y/entries`
- `/underwater/forward/3y/min`
- `/underwater/forward/3y/p5`
- `/underwater/forward/3y/p50`
- `/underwater/forward/3y/share_negative`
- `/underwater/forward/3y/skipped_no_full_horizon`

## 今天新出现的数（21 个）落在这几块上

- `/ahead_day_weight/rows`
- `/capacity_edge/summary`

## 这张面自己什么时候算陈旧（r1834）

- 本面在产物里记下它读的那两张日页的字节指纹（`inputs.today` / `inputs.prev`：`day`／`file`／`bytes`／`sha256`）。`--check` **先比字节，再比数字**：日页在写完面之后被重写过（CEO 页有同链生成腿，这是常态）→ 报 `STALE` 并点名是哪张页、指纹从哪个前缀换到哪个前缀；最新两张日页已经换了一对 → 同样 `STALE`；**面里没有指纹**（早于本版写的面）→ 也报 `STALE`，不当作通过。
- 只有字节仍然对得上、数字却对不上，才是 `FACE_DOES_NOT_REPRODUCE`——那才是本面算错了。
- 为什么要分开：两种失败以前都印成一串 `counts.*`，读的人分不清「页动过」和「面坏了」，而链上的修复规则只对写着 stale 的那种付重算（别的重算=把闸变成抹红机器）。

## 怎么读

- `CLOCK`＝钟面（`age_h`/`silent_h`/`lag_days` 这类）：没有新 bar 也该走，不构成问题；但它的存在说明「哪些数允许自己走」是**名单制**的，名单写在本脚本顶部，不由数据推出来。
- `DATA_ADVANCED`＝数据推进了，所有定价读数都允许动。
- `RECOVERED_OLD_VALUE`＝昨天那个数今天还在页上，只是换了名字——那是**改名**不是重算；读的人必须知道这一点，否则会把「口径换了」读成「今天变了」。
- `DECLARED_RULER`＝同一块里的口径句（`ruler`/`basis`/`convention`）改了，位移由它自己声明；句子改了而读者没看见，等于数被悄悄换了定义。
- `SECTION_ADVANCED`＝这一**节**自己换了代（标题那根 bar 两天相同，这一节不同，按 `results/live_book_section_bars.json` 判）：不是同 bar 重算漂移，而是页面里混着两代数据（页面本身另有 `PAGE_MIXES_BARS` 面在报）。
- `INPUT_IDENTITY_CHANGED`＝这一节**拿什么算**变了：它在自己身上写下的面板指纹（16 位十六进制）两天不同。族面是按「几个臂已重算」分批定价的，换一批臂，同一根 bar 上这一节的数就会动——这是它自己的输入变了，不是它在同一天改了口径。本档与 `DECLARED_RULER` 同一弱点：它信的是这一节自己的宣告，不独立复算。
- `QUOTED_FROM_SOURCE`＝这个数不是这页算的：它的块里写着 `source`（如`results/x.json:fresh_pairs`），而那个文件**现在**读到的值正好等于今天印的值。页只是转抄，动的是被引用的那张面（另一条车道）；写这张面的人不是改数的人。
- `UNEXPLAINED`＝既没有旧值留存、也没有口径声明——**这一档非零就是本面要报的事**。

## 未验证（如实）

- 只比**相邻两天**：更早的口径变更若在两页之前发生，本面看不见（可手工指定更多日页，未做）。
- 「旧值仍在」靠数值相等判定（相对 1e-9）：两个无关的数恰好相等的概率不低，所以 `RECOVERED_OLD_VALUE` 是**线索**不是证明，行里同时印出它在哪个键上，供人核。
- 钟面名单是写死的：新出现的钟面字段会被算成 `MOVED`，本面会如实报（宁可多报）。
- 本面不判「这个改动是否合理」，也不碰任何生产件；它只读已发布日页。
