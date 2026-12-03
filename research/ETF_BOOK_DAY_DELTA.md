# 隔夜差：同一根 bar 上，这页动了哪些数（r1761）

- 比较：`LIVE-BOOK-20261202.json` → `LIVE-BOOK-20261203.json`
- 价格依据：2026-12-03（前一天 2026-12-02）｜数据截止：2026-12-03（前一天 2026-12-02）
- 判决：**DATA_ADVANCED**

## 一句话
两天**不是同一根 bar**（2026-12-02 → 2026-12-03），数据推进了，先分不清“数据动”和“口径动”；这一面在数据日推进的隔夜不给任何指控，只记录 **290** 个位移与 **0** 个新增叶子。

## 动的数（全部 290 个）

| 数字 | 昨天 | 今天 | 判读 | 依据 |
|---|---|---|---|---|
| `/admission/capacity_cny` | 104899260.0 | 104408590.0 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/gap_pp` | 3.1 | 3.09 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag0_pct` | 70.71 | 70.7 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag1_pct` | 73.81 | 73.79 | DATA_ADVANCED |  |
| `/admission/margin_to_line` | -0.0071 | -0.007 | DATA_ADVANCED |  |
| `/admission/phase/margin_pp` | 9.13 | 9.35 | DATA_ADVANCED |  |
| `/admission/phase/median_top2_share` | 0.7913 | 0.7935 | DATA_ADVANCED |  |
| `/admission/phase/spread_pp` | 11.61 | 11.49 | DATA_ADVANCED |  |
| `/admission/phase_admission/admit_phases` | 4 | 5 | DATA_ADVANCED |  |
| `/admission/phase_admission/cagr_min_pct` | 7.18 | 7.19 | DATA_ADVANCED |  |
| `/admission/phase_admission/cagr_spread_pp` | 4.3 | 4.29 | DATA_ADVANCED |  |
| `/admission/phase_admission/deny_phases` | 1 | 0 | DATA_ADVANCED |  |
| `/admission/phase_admission/oos_sharpe_max` | 1.7532 | 1.7525 | DATA_ADVANCED |  |
| `/admission/phase_admission/oos_sharpe_min` | 0.6973 | 0.7011 | DATA_ADVANCED |  |
| `/admission/phase_admission/oos_sharpe_spread` | 1.0559 | 1.0514 | DATA_ADVANCED |  |
| `/admission/phase_admission/spread_A1` | 4.3 | 4.29 | DATA_ADVANCED |  |
| `/admission/phase_admission/spread_A1_margin` | 2.34 | 2.36 | DATA_ADVANCED |  |
| `/admission/phase_admission/spread_S1` | 1.0559 | 1.0514 | DATA_ADVANCED |  |
| `/admission/phase_admission/spread_S1_margin` | 0.4859 | 0.48 | DATA_ADVANCED |  |
| `/admission/prior/top2_share` | 0.7094 | 0.7071 | DATA_ADVANCED |  |
| `/admission/reads/capacity_by_capital/10M/impact_pct_of_adv` | 2.1373 | 2.1573 | DATA_ADVANCED |  |
| `/admission/reads/capacity_by_capital/1M/impact_pct_of_adv` | 0.2137 | 0.2157 | DATA_ADVANCED |  |
| `/admission/reads/oos_sharpe` | 1.7532 | 1.7525 | DATA_ADVANCED |  |
| `/admission/top2_share` | 0.7071 | 0.707 | DATA_ADVANCED |  |
| `/admission/worst` | 1.1265 | 1.1425 | DATA_ADVANCED |  |
| `/authority/owner_silent_h` | 345.4 | 363.7 | CLOCK |  |
| `/bets/effective_bets` | 2.242165937218292 | 2.273771199089651 | DATA_ADVANCED |  |
| `/bets/risk_split` | 4.989596336550159 | 4.9919627409151355 | DATA_ADVANCED |  |
| `/book_amount_cny` | 431313.7 | 431155.4 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_max_cny` | 9317245.39 | 8618785.09 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_median_cny` | 4883938.62 | 4801283.68 | DATA_ADVANCED |  |
| `/capacity_edge/summary/capital_where_at_line_today_cny` | 4678791.78 | 4635510.54 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/0` | 0.1073 | 0.116 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/1` | 0.116 | 0.1252 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/10` | 0.1762 | 0.1767 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/11` | 0.1767 | 0.177 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/12` | 0.177 | 0.1815 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/13` | 0.1815 | 0.1853 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/14` | 0.1853 | 0.1906 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/15` | 0.1906 | 0.1919 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/16` | 0.1919 | 0.199 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/17` | 0.199 | 0.1994 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/18` | 0.1994 | 0.2015 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/19` | 0.2015 | 0.2045 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/2` | 0.1252 | 0.1384 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/20` | 0.2045 | 0.2048 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/21` | 0.2048 | 0.2083 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/22` | 0.2083 | 0.2086 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/23` | 0.2086 | 0.2112 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/24` | 0.2112 | 0.2118 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/25` | 0.2118 | 0.2137 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/26` | 0.2137 | 0.2154 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/27` | 0.2154 | 0.2157 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/3` | 0.1384 | 0.153 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/4` | 0.153 | 0.161 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/5` | 0.161 | 0.1656 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/6` | 0.1656 | 0.1667 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/7` | 0.1667 | 0.1732 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/8` | 0.1732 | 0.1744 | DATA_ADVANCED |  |
| `/capacity_edge/summary/distinct_readings_pct/9` | 0.1744 | 0.1762 | DATA_ADVANCED |  |
| `/capacity_edge/summary/gap_to_lens_cny` | -3678791.78 | -3635510.54 | DATA_ADVANCED |  |
| `/capacity_edge/summary/reading_best_pct` | 0.1073 | 0.116 | DATA_ADVANCED |  |
| `/capacity_edge/summary/reading_today_pct` | 0.2137 | 0.2157 | DATA_ADVANCED |  |
| `/carry_regime/base/cash_share` | 0.5656 | 0.5655 | DATA_ADVANCED |  |
| `/carry_regime/base/observed_pct` | 12.11 | 12.1 | DATA_ADVANCED |  |
| `/carry_regime/base/pp_per_100bp` | 0.333 | 0.318 | DATA_ADVANCED |  |
| `/carry_regime/base/zero_pct` | 11.07 | 11.06 | DATA_ADVANCED |  |
| `/carry_regime/cash_rates/today_bar_lag` | 0 | 1 | DATA_ADVANCED |  |
| `/carry_regime/identity/published_bars` | 706 | 707 | DATA_ADVANCED |  |
| `/carry_regime/identity/published_cagr` | 0.1211 | 0.121 | DATA_ADVANCED |  |
| `/carry_regime/identity/rebuilt_bars` | 706 | 707 | DATA_ADVANCED |  |
| `/carry_regime/identity/rebuilt_cagr` | 0.1211 | 0.121 | DATA_ADVANCED |  |
| `/carry_regime/quote_lag` | 0 | 1 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/flat_today_pct` | 6.55 | 6.54 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/observed_pct` | 6.82 | 6.81 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/zero_pct` | 5.46 | 5.45 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/cash_share` | 0.5656 | 0.5655 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/observed_pct` | 12.11 | 12.1 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/pp_per_100bp` | 0.333 | 0.318 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/zero_pct` | 11.07 | 11.06 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/carry_pp` | 0.67 | 0.68 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/flat_today_pct` | 17.36 | 17.35 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/observed_pct` | 17.5 | 17.49 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/vol_pct` | 11.01 | 11.0 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/zero_pct` | 16.83 | 16.81 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/cash_share` | 0.0201 | 0.02 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/flat_today_pct` | 25.27 | 25.25 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/observed_pct` | 25.29 | 25.26 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/pp_per_100bp` | 0.03 | 0.015 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/vol_pct` | 16.32 | 16.31 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/zero_pct` | 25.24 | 25.21 | DATA_ADVANCED |  |
| `/cash_amount_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/cash_handshake/cash_amount_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/cash_handshake/worst_case_annual_cny` | 7165.0 | 7167.0 | DATA_ADVANCED |  |
| `/cash_ladder/cash_amount_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_realized_1y` | 7404.0 | 7406.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_spot` | 7450.0 | 7452.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_realized_1y` | 6411.0 | 6413.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_spot` | 7393.0 | 7395.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_realized_1y` | 8159.0 | 8161.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_spot` | 7507.0 | 7509.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/3/annual_cny_realized_1y` | 8371.0 | 8373.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/3/annual_cny_spot` | 7450.0 | 7452.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/4/annual_cny_realized_1y` | 8360.0 | 8362.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/4/annual_cny_spot` | 7592.0 | 7594.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_realized_1y` | 8132.0 | 8134.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_spot` | 7592.0 | 7594.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/annual_cny` | 10056.0 | 10055.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/book_cagr_with_pct` | 12.03 | 12.07 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/book_cagr_without_pct` | 11.45 | 11.48 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/declared/cagr_with_pct` | 9.75 | 9.81 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/declared/cagr_without_pct` | 9.17 | 9.23 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/declared/sharpe_with` | 0.933 | 0.938 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/declared_gap_pp` | -2.28 | -2.26 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/gap_vs_spot_bp` | -45.82 | -45.77 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/gap_vs_spot_cny` | -2606.0 | -2604.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/pct` | 1.7682 | 1.7677 | DATA_ADVANCED |  |
| `/cash_money/block/cash_amount_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/annual_cny` | 7664.0 | 7666.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/net_annual_cny` | 6282.0 | 6283.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/annual_cny` | 7450.0 | 7452.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/net_annual_cny` | 6068.0 | 6070.0 | DATA_ADVANCED |  |
| `/cash_money/block/spread_vs_window_cny` | -4355.0 | -4352.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/annual_cny` | 11805.0 | 11804.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_annual_cny` | 10423.0 | 10422.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_pct` | 1.8328 | 1.8321 | DATA_ADVANCED |  |
| `/cash_money/block/window/pct` | 2.0758 | 2.0751 | DATA_ADVANCED |  |
| `/cash_money/forward/book/pct` | 1.7682 | 1.7677 | DATA_ADVANCED |  |
| `/cash_money/forward/cash_amount_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/cash_money/forward/gap_bp` | 70.15 | 70.1 | DATA_ADVANCED |  |
| `/cash_money/forward/gap_bp_gross` | 45.82 | 45.77 | DATA_ADVANCED |  |
| `/cash_yield/annual_cny` | 7450.0 | 7452.0 | DATA_ADVANCED |  |
| `/causal_rebuild/elapsed_sec` | 108.2 | 88.3 | CLOCK |  |
| `/concentration/baseline/sharpe` | 0.99 | 0.991 | DATA_ADVANCED |  |
| `/concentration/baseline/vol` | 0.1016 | 0.1015 | DATA_ADVANCED |  |
| `/concentration/baseline/years` | 6.91 | 6.92 | DATA_ADVANCED |  |
| `/concentration/names_negative` | 72 | 71 | DATA_ADVANCED |  |
| `/concentration/sleeve/delta_cagr_pp` | -3.91 | -3.9 | DATA_ADVANCED |  |
| `/concentration/sleeve/stats/full/cagr` | 0.0569 | 0.057 | DATA_ADVANCED |  |
| `/concentration/sleeve/stats/full/sharpe` | 0.625 | 0.626 | DATA_ADVANCED |  |
| `/concentration/sleeve/stats/full/years` | 6.91 | 6.92 | DATA_ADVANCED |  |
| `/concentration/sleeve/stats/oos/cagr` | 0.1236 | 0.1238 | DATA_ADVANCED |  |
| `/concentration/sleeve/stats/oos/sharpe` | 1.247 | 1.248 | DATA_ADVANCED |  |
| `/concentration/top/0/share` | 0.0752 | 0.0751 | DATA_ADVANCED |  |
| `/concentration/top/1/share` | 0.0748 | 0.0747 | DATA_ADVANCED |  |
| `/concentration/top/2/share` | 0.0737 | 0.0736 | DATA_ADVANCED |  |
| `/concentration/top3_share` | 0.2236 | 0.2234 | DATA_ADVANCED |  |
| `/concentration/top_k_out/delta_cagr_pp` | -2.24 | -2.23 | DATA_ADVANCED |  |
| `/concentration/top_k_out/stats/full/cagr` | 0.0736 | 0.0737 | DATA_ADVANCED |  |
| `/concentration/top_k_out/stats/full/sharpe` | 0.785 | 0.786 | DATA_ADVANCED |  |
| `/concentration/top_k_out/stats/full/vol` | 0.1006 | 0.1005 | DATA_ADVANCED |  |
| `/concentration/top_k_out/stats/full/years` | 6.91 | 6.92 | DATA_ADVANCED |  |
| `/concentration/top_k_out/stats/oos/cagr` | 0.1477 | 0.1478 | DATA_ADVANCED |  |
| `/concentration/top_k_out/stats/oos/sharpe` | 1.445 | 1.447 | DATA_ADVANCED |  |
| `/derisk/mechanism/0/annual_sum_pp` | 82.1028 | 82.1188 | DATA_ADVANCED |  |
| `/derisk/mechanism/0/delta_annual_sum_pp` | -31.7089 | -31.7123 | DATA_ADVANCED |  |
| `/derisk/mechanism/0/top2_share` | 0.7071 | 0.707 | DATA_ADVANCED |  |
| `/derisk/mechanism/1/annual_sum_pp` | 88.2507 | 88.2598 | DATA_ADVANCED |  |
| `/derisk/mechanism/1/delta_annual_sum_pp` | -25.561 | -25.5713 | DATA_ADVANCED |  |
| `/derisk/mechanism/1/top2_share` | 0.7746 | 0.7745 | DATA_ADVANCED |  |
| `/derisk/mechanism/2/annual_sum_pp` | 104.8288 | 104.8447 | DATA_ADVANCED |  |
| `/derisk/mechanism/2/delta_annual_sum_pp` | -8.9829 | -8.9864 | DATA_ADVANCED |  |
| `/derisk/mechanism/2/top2_share` | 0.7459 | 0.7458 | DATA_ADVANCED |  |
| `/derisk/mechanism/3/annual_sum_pp` | 90.1135 | 90.1329 | DATA_ADVANCED |  |
| `/derisk/mechanism/3/delta_top2` | 0.1104 | 0.1103 | DATA_ADVANCED |  |
| `/derisk/mechanism/3/top2_share` | 0.8109 | 0.8107 | DATA_ADVANCED |  |
| `/excess_pp` | 9.23 | 9.25 | DATA_ADVANCED |  |
| `/family_coherence/receipt/group_arms` | 11 | 5 | DATA_ADVANCED |  |
| `/fleet/rows/0/age_h` | 343.69 | 359.1 | CLOCK |  |
| `/fleet/rows/1/age_h` | 806.86 | 822.27 | CLOCK |  |
| `/fleet/rows/2/age_h` | 1.01 | 0.55 | CLOCK |  |
| `/forward/bars` | 29 | 30 | DATA_ADVANCED |  |
| `/forward/nav` | 0.9964494368 | 0.997453906 | DATA_ADVANCED |  |
| `/forward/since_inception_pct` | -0.3551 | -0.2546 | DATA_ADVANCED |  |
| `/gap/elapsed_sec` | 90.7 | 78.5 | CLOCK |  |
| `/k_gap/account_base_gap_cny` | 25316.3 | 25474.6 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/lots_at_rule` | 712 | 540 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/lots_ordered` | 673 | 510 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/next_lot_dk_pp` | 0.0051 | 0.0149 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/price` | 1.281 | 1.69 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/short_cny` | 4995.9 | 5070.0 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/short_lots` | 39 | 30 | DATA_ADVANCED |  |
| `/k_gap/cheapest_next_lot/short_shares` | 3900 | 3000 | DATA_ADVANCED |  |
| `/k_gap/rows/0/lots_at_rule` | 712 | 714 | DATA_ADVANCED |  |
| `/k_gap/rows/0/lots_ordered` | 673 | 675 | DATA_ADVANCED |  |
| `/k_gap/rows/0/next_lot_dk_pp` | 0.0051 | 0.0318 | DATA_ADVANCED |  |
| `/k_gap/rows/0/price` | 1.281 | 1.278 | DATA_ADVANCED |  |
| `/k_gap/rows/0/short_cny` | 4995.9 | 4984.2 | DATA_ADVANCED |  |
| `/k_gap/rows/2/lots_at_rule` | 473 | 467 | DATA_ADVANCED |  |
| `/k_gap/rows/2/lots_ordered` | 447 | 441 | DATA_ADVANCED |  |
| `/k_gap/rows/2/next_lot_dk_pp` | 0.0674 | 0.0188 | DATA_ADVANCED |  |
| `/k_gap/rows/2/price` | 1.93 | 1.954 | DATA_ADVANCED |  |
| `/k_gap/rows/2/short_cny` | 5018.0 | 5080.4 | DATA_ADVANCED |  |
| `/k_gap/rows/3/lots_at_rule` | 821 | 823 | DATA_ADVANCED |  |
| `/k_gap/rows/3/lots_ordered` | 776 | 778 | DATA_ADVANCED |  |
| `/k_gap/rows/3/next_lot_dk_pp` | 0.0366 | 0.031 | DATA_ADVANCED |  |
| `/k_gap/rows/3/price` | 1.112 | 1.109 | DATA_ADVANCED |  |
| `/k_gap/rows/3/short_cny` | 5004.0 | 4990.5 | DATA_ADVANCED |  |
| `/k_gap/rows/4/lots_at_rule` | 536 | 540 | DATA_ADVANCED |  |
| `/k_gap/rows/4/lots_ordered` | 507 | 510 | DATA_ADVANCED |  |
| `/k_gap/rows/4/next_lot_dk_pp` | 0.0662 | 0.0149 | DATA_ADVANCED |  |
| `/k_gap/rows/4/price` | 1.702 | 1.69 | DATA_ADVANCED |  |
| `/k_gap/rows/4/short_cny` | 4935.8 | 5070.0 | DATA_ADVANCED |  |
| `/k_gap/rows/4/short_lots` | 29 | 30 | DATA_ADVANCED |  |
| `/k_gap/rows/4/short_shares` | 2900 | 3000 | DATA_ADVANCED |  |
| `/k_gap/short_share_of_book_pct` | 5.4625 | 5.5 | DATA_ADVANCED |  |
| `/k_gap/short_total_cny` | 24943.3 | 25114.7 | DATA_ADVANCED |  |
| `/money_cny/benchmark_annual_cny` | 28800.0 | 28500.0 | DATA_ADVANCED |  |
| `/money_cny/excess_annual_cny` | 92300.0 | 92500.0 | DATA_ADVANCED |  |
| `/money_cny/expected_annual_cny` | 121100.0 | 121000.0 | DATA_ADVANCED |  |
| `/next_decision_bars` | 5 | 4 | DATA_ADVANCED |  |
| `/order/0/amount_cny` | 86211.3 | 86265.0 | DATA_ADVANCED |  |
| `/order/0/lots` | 673 | 675 | DATA_ADVANCED |  |
| `/order/0/price` | 1.281 | 1.278 | DATA_ADVANCED |  |
| `/order/0/shares` | 67300 | 67500 | DATA_ADVANCED |  |
| `/order/2/amount_cny` | 86271.0 | 86171.4 | DATA_ADVANCED |  |
| `/order/2/lots` | 447 | 441 | DATA_ADVANCED |  |
| `/order/2/price` | 1.93 | 1.954 | DATA_ADVANCED |  |
| `/order/2/shares` | 44700 | 44100 | DATA_ADVANCED |  |
| `/order/3/amount_cny` | 86291.2 | 86280.2 | DATA_ADVANCED |  |
| `/order/3/lots` | 776 | 778 | DATA_ADVANCED |  |
| `/order/3/price` | 1.112 | 1.109 | DATA_ADVANCED |  |
| `/order/3/shares` | 77600 | 77800 | DATA_ADVANCED |  |
| `/order/4/amount_cny` | 86291.4 | 86190.0 | DATA_ADVANCED |  |
| `/order/4/lots` | 507 | 510 | DATA_ADVANCED |  |
| `/order/4/price` | 1.702 | 1.69 | DATA_ADVANCED |  |
| `/order/4/shares` | 50700 | 51000 | DATA_ADVANCED |  |
| `/positions/engine_book/divergence/book_k` | 0.431314 | 0.431155 | DATA_ADVANCED |  |
| `/positions/engine_book/divergence/k_gap` | 0.025316 | 0.025475 | DATA_ADVANCED |  |
| `/positions/engine_book/divergence/notional_gap_cny` | 25316.0 | 25475.0 | DATA_ADVANCED |  |
| `/positions/engine_book/tail/nav_units` | 1.45809571 | 1.45817008 | DATA_ADVANCED |  |
| `/positions/engine_book/tail/rf` | 2.863e-05 | 3.589e-05 | DATA_ADVANCED |  |
| `/positions/ledger_row/cash_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/0/amount_cny` | 86291.4 | 86190.0 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/0/lots` | 507 | 510 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/0/price` | 1.702 | 1.69 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/1/amount_cny` | 86271.0 | 86171.4 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/1/lots` | 447 | 441 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/1/price` | 1.93 | 1.954 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/2/amount_cny` | 86211.3 | 86265.0 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/2/lots` | 673 | 675 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/2/price` | 1.281 | 1.278 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/4/amount_cny` | 86291.2 | 86280.2 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/4/lots` | 776 | 778 | DATA_ADVANCED |  |
| `/positions/ledger_row/holdings/4/price` | 1.112 | 1.109 | DATA_ADVANCED |  |
| `/positions/ledger_row/k` | 0.431314 | 0.431155 | DATA_ADVANCED |  |
| `/positions/ledger_row/risk_book_cny` | 431313.7 | 431155.4 | DATA_ADVANCED |  |
| `/positions/next_order_base/cash_cny` | 568686.3 | 568844.6 | DATA_ADVANCED |  |
| `/positions/next_order_base/risk_book_cny` | 431313.7 | 431155.4 | DATA_ADVANCED |  |
| `/positions/replay/cash_interest_cny` | 560.53 | 539.08 | DATA_ADVANCED |  |
| `/positions/replay/legs_first_bar` | 442860.1 | 439481.4 | DATA_ADVANCED |  |
| `/positions/replay/legs_last_bar` | 431313.7 | 431155.4 | DATA_ADVANCED |  |
| `/positions/replay/legs_ret` | -0.02607234 | -0.01894506 | DATA_ADVANCED |  |
| `/positions/replay/rf_missing_bars` | 0 | 1 | DATA_ADVANCED |  |
| `/roster_audit/local_copies/0/laneside/value` | 0 | 181 | DATA_ADVANCED |  |
| `/same_beta_benchmark/bars` | 706 | 707 | DATA_ADVANCED |  |
| `/same_beta_benchmark/cagr` | 0.0288 | 0.0285 | DATA_ADVANCED |  |
| `/same_beta_benchmark/sharpe` | 0.757 | 0.747 | DATA_ADVANCED |  |
| `/sibling_gap/immaterial_gain_cny` | 281.4 | 208.0 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/0/gap_median_pp` | 0.196 | 0.1698 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/0/live_alternatives` | 4 | 3 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/gap_today_pp` | 0.3267 | 0.2405 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/label_gap_median_pp` | 0.196 | 0.1698 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/days` | 124 | 1508 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/gap_change_median_pp` | 0.196 | 0.1698 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/half_split_mean_pp/0` | -4.7541 | -38.5773 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/half_split_mean_pp/1` | -1.0203 | -0.6815 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/last_year_mean_pp` | -2.8872 | -1.9936 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/max_pp` | 0.5142 | 7.2225 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/mean_pp` | -2.8872 | -19.6294 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/median_pp` | -2.6489 | -4.4691 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/min_pp` | -7.7148 | -187.5844 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/nav_base_offset_pp` | 33.4299 | 28.9188 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/sd_pp` | 2.2347 | 42.7662 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/share_days_positive` | 0.0968 | 0.193 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/today_gap_pp` | 0.3267 | 0.2405 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/today_percentile` | 97.58 | 82.63 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/today_z` | 1.438 | 0.465 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/steps/0/jump_pp` | -1.4403 | 160.7249 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/today_gain_cny` | 281.4 | 208.0 | DATA_ADVANCED |  |
| `/stress/n_days` | 5293 | 5294 | DATA_ADVANCED |  |
| `/ticket_book/bars` | 706 | 707 | DATA_ADVANCED |  |
| `/ticket_book/cagr` | 0.1211 | 0.121 | DATA_ADVANCED |  |
| `/vs_basket/basket_nav` | 0.9648643052 | 0.969796789 | DATA_ADVANCED |  |
| `/vs_basket/book_nav` | 0.9964494368 | 0.997453906 | DATA_ADVANCED |  |
| `/vs_basket/excess_pp` | 3.2735 | 2.8518 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/1y` | 23.455 | 23.452 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/2y` | 16.585 | 16.583 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/3y` | 13.542 | 13.54 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/6m` | 33.17 | 33.166 | DATA_ADVANCED |  |

## 今天没有了的数（12 个，列前 40）

- `/family_coherence/panels_detail/1/bars`
- `/family_coherence/panels_detail/1/bars_fewer_than_newest`
- `/family_coherence/panels_detail/1/columns`
- `/family_coherence/panels_detail/2/bars`
- `/family_coherence/panels_detail/2/bars_fewer_than_newest`
- `/family_coherence/panels_detail/2/columns`
- `/family_coherence/panels_detail/3/bars`
- `/family_coherence/panels_detail/3/bars_fewer_than_newest`
- `/family_coherence/panels_detail/3/columns`
- `/family_coherence/receipt/elapsed_sec`
- `/sibling_gap/pairs/0/steps/1/jump_pp`
- `/sibling_gap/pairs/0/steps/2/jump_pp`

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
