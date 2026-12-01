# 隔夜差：同一根 bar 上，这页动了哪些数（r1761）

- 比较：`LIVE-BOOK-20261130.json` → `LIVE-BOOK-20261201.json`
- 价格依据：2026-12-01（前一天 2026-11-30）｜数据截止：2026-12-01（前一天 2026-11-30）
- 判决：**DATA_ADVANCED**

## 一句话
两天**不是同一根 bar**（2026-11-30 → 2026-12-01），数据推进了，先分不清“数据动”和“口径动”；这一面在数据日推进的隔夜不给任何指控，只记录 **292** 个位移与 **51** 个新增叶子。

## 动的数（全部 292 个）

| 数字 | 昨天 | 今天 | 判读 | 依据 |
|---|---|---|---|---|
| `/admission/capacity_cny` | 53128926.0 | 100277141.0 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/gap_pp` | 3.21 | 3.13 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag0_cagr_pct` | 11.37 | 11.45 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag0_pct` | 71.35 | 70.94 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag1_cagr_pct` | 10.35 | 10.42 | DATA_ADVANCED |  |
| `/admission/concentration_caliber/lag1_pct` | 74.56 | 74.07 | DATA_ADVANCED |  |
| `/admission/margin_to_line` | -0.0135 | -0.0094 | DATA_ADVANCED |  |
| `/admission/reads/cagr_after_cost_pct` | 11.37 | 11.45 | DATA_ADVANCED |  |
| `/admission/reads/capacity_by_capital/10M/impact_pct_of_adv` | 3.716 | 2.1177 | DATA_ADVANCED |  |
| `/admission/reads/capacity_by_capital/1M/impact_pct_of_adv` | 0.3716 | 0.2118 | DATA_ADVANCED |  |
| `/admission/reads/oos_sharpe` | 1.7317 | 1.7458 | DATA_ADVANCED |  |
| `/admission/top2_share` | 0.7135 | 0.7094 | DATA_ADVANCED |  |
| `/admission/worst` | 0.3846 | 0.8618 | DATA_ADVANCED |  |
| `/authority/owner_silent_h` | 305.2 | 314.0 | CLOCK |  |
| `/backtest_band/5 名·可执行单口径（本单这份账）/full/cagr_pct` | 7.6 | 7.59 | DATA_ADVANCED |  |
| `/backtest_band/5 名·可执行单口径（本单这份账）/full/sharpe` | 1.33 | 1.32 | DATA_ADVANCED |  |
| `/backtest_band/5 名·可执行单口径（本单这份账）/oos/cagr_pct` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/full/bars` | 1674 | 1675 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/full/cagr` | 0.1574 | 0.1571 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/full/cagr_pp` | 15.74 | 15.71 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/full/sharpe` | 1.001 | 0.999 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/oos/cagr` | 0.2416 | 0.2408 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/oos/cagr_pp` | 24.16 | 24.08 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/oos/sharpe` | 1.477 | 1.472 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/oos/vol` | 0.1618 | 0.1617 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/ticket_window/cagr` | 0.2416 | 0.2408 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/ticket_window/cagr_pp` | 24.16 | 24.08 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/ticket_window/sharpe` | 1.477 | 1.472 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/causal/ticket_window/vol` | 0.1618 | 0.1617 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/full/bars` | 1673 | 1674 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/full/cagr` | 0.1612 | 0.1621 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/full/cagr_pp` | 16.12 | 16.21 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/full/sharpe` | 1.033 | 1.038 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/full/vol` | 0.1638 | 0.1637 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/oos/cagr` | 0.2282 | 0.2303 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/oos/cagr_pp` | 22.82 | 23.03 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/oos/sharpe` | 1.441 | 1.453 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/oos/vol` | 0.1574 | 0.1573 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/ticket_window/cagr` | 0.2282 | 0.2303 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/ticket_window/cagr_pp` | 22.82 | 23.03 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/ticket_window/sharpe` | 1.441 | 1.453 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/card/published/ticket_window/vol` | 0.1574 | 0.1573 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/full/bars` | 1674 | 1675 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/full/cagr` | 0.1688 | 0.1685 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/full/cagr_pp` | 16.88 | 16.85 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/full/sharpe` | 1.03 | 1.028 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/oos/cagr` | 0.2571 | 0.2563 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/oos/cagr_pp` | 25.71 | 25.63 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/oos/sharpe` | 1.523 | 1.519 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/oos/vol` | 0.1658 | 0.1657 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/ticket_window/cagr` | 0.2571 | 0.2563 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/ticket_window/cagr_pp` | 25.71 | 25.63 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/ticket_window/sharpe` | 1.523 | 1.519 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/causal/ticket_window/vol` | 0.1658 | 0.1657 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/full/bars` | 1673 | 1674 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/full/cagr` | 0.1766 | 0.1775 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/full/cagr_pp` | 17.66 | 17.75 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/full/sharpe` | 1.08 | 1.085 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/oos/cagr` | 0.2481 | 0.2502 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/oos/cagr_pp` | 24.81 | 25.02 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/oos/sharpe` | 1.508 | 1.519 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/oos/vol` | 0.1621 | 0.162 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/ticket_window/cagr` | 0.2481 | 0.2502 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/ticket_window/cagr_pp` | 24.81 | 25.02 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/ticket_window/sharpe` | 1.508 | 1.519 | DATA_ADVANCED |  |
| `/band_ruler/cells/book/ticket/published/ticket_window/vol` | 0.1621 | 0.162 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/full/bars` | 1673 | 1674 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/full/cagr` | 0.0948 | 0.0956 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/full/cagr_pp` | 9.48 | 9.56 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/full/sharpe` | 0.979 | 0.986 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/oos/cagr` | 0.1727 | 0.1746 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/oos/cagr_pp` | 17.27 | 17.46 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/oos/sharpe` | 1.631 | 1.647 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/ticket_window/cagr` | 0.1727 | 0.1746 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/ticket_window/cagr_pp` | 17.27 | 17.46 | DATA_ADVANCED |  |
| `/band_ruler/cells/card/12/vol08/ticket_window/sharpe` | 1.631 | 1.647 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/full/bars` | 1546 | 1547 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/full/cagr` | 0.0702 | 0.0701 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/full/cagr_pp` | 7.02 | 7.01 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/full/sharpe` | 1.273 | 1.27 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/full/years` | 6.37 | 6.38 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/oos/cagr` | 0.1149 | 0.1146 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/oos/cagr_pp` | 11.49 | 11.46 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/oos/sharpe` | 1.597 | 1.593 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/ticket_window/cagr` | 0.1149 | 0.1146 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/ticket_window/cagr_pp` | 11.49 | 11.46 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/cost10/ticket_window/sharpe` | 1.597 | 1.593 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/full/bars` | 1546 | 1547 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/full/cagr` | 0.0717 | 0.0716 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/full/cagr_pp` | 7.17 | 7.16 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/full/sharpe` | 1.297 | 1.295 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/full/years` | 6.37 | 6.38 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/oos/cagr` | 0.1169 | 0.1166 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/oos/cagr_pp` | 11.69 | 11.66 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/oos/sharpe` | 1.622 | 1.618 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/oos/vol` | 0.0728 | 0.0727 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/ticket_window/cagr` | 0.1169 | 0.1166 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/ticket_window/cagr_pp` | 11.69 | 11.66 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/ticket_window/sharpe` | 1.622 | 1.618 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/card/ticket_window/vol` | 0.0728 | 0.0727 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/full/bars` | 1546 | 1547 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/full/cagr` | 0.076 | 0.0759 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/full/cagr_pp` | 7.6 | 7.59 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/full/sharpe` | 1.326 | 1.324 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/full/years` | 6.37 | 6.38 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/oos/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/oos/cagr` | 0.1214 | 0.1211 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/oos/cagr_pp` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/oos/sharpe` | 1.663 | 1.658 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/oos/vol` | 0.0736 | 0.0735 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/ticket_window/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/ticket_window/cagr` | 0.1214 | 0.1211 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/ticket_window/cagr_pp` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/ticket_window/sharpe` | 1.663 | 1.658 | DATA_ADVANCED |  |
| `/band_ruler/cells/held/causal/ticket/ticket_window/vol` | 0.0736 | 0.0735 | DATA_ADVANCED |  |
| `/band_ruler/dial_prices/ordering/price_pp` | -0.38 | -0.5 | DATA_ADVANCED |  |
| `/band_ruler/dial_prices/window/price_pp` | 4.52 | 4.5 | DATA_ADVANCED |  |
| `/book_amount_cny` | 431339.9 | 431310.9 | DATA_ADVANCED |  |
| `/cash_amount_cny` | 568660.1 | 568689.1 | DATA_ADVANCED |  |
| `/cash_handshake/cash_amount_cny` | 568660.1 | 568689.1 | DATA_ADVANCED |  |
| `/cash_ladder/cash_amount_cny` | 568660.1 | 568689.1 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_spot` | 7307.0 | 7308.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_realized_1y` | 6388.0 | 6389.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_realized_1y` | 8118.0 | 8119.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_realized_1y` | 8160.0 | 8161.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_spot` | 7705.0 | 7706.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/gap_vs_spot_cny` | -2749.0 | -2750.0 | DATA_ADVANCED |  |
| `/cash_money/block/cash_amount_cny` | 568660.1 | 568689.1 | DATA_ADVANCED |  |
| `/cash_money/block/fee_cny_per_year` | 1376.0 | 1382.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/net_annual_cny` | 6294.0 | 6289.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/net_pct` | 1.1069 | 1.1059 | DATA_ADVANCED |  |
| `/cash_money/block/rolls_per_year` | 242 | 243 | DATA_ADVANCED |  |
| `/cash_money/block/spot/annual_cny` | 7307.0 | 7308.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/net_annual_cny` | 5931.0 | 5926.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/net_pct` | 1.043 | 1.042 | DATA_ADVANCED |  |
| `/cash_money/block/spread_vs_window_cny` | -4505.0 | -4502.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/annual_cny` | 11813.0 | 11809.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_annual_cny` | 10437.0 | 10427.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_pct` | 1.8353 | 1.8336 | DATA_ADVANCED |  |
| `/cash_money/block/window/pct` | 2.0773 | 2.0766 | DATA_ADVANCED |  |
| `/cash_money/forward/cash_amount_cny` | 568660.1 | 568689.1 | DATA_ADVANCED |  |
| `/cash_yield/annual_cny` | 7307.0 | 7308.0 | DATA_ADVANCED |  |
| `/causal_rebuild/elapsed_sec` | 91.9 | 105.7 | CLOCK |  |
| `/excess_pp` | 9.2 | 9.21 | DATA_ADVANCED |  |
| `/family_coherence/floor_extrapolation/gap_pp` | 0.5 | -0.257 | DATA_ADVANCED |  |
| `/family_coherence/floor_extrapolation/predicted_pp` | 0.28 | 1.037 | DATA_ADVANCED |  |
| `/family_coherence/floor_extrapolation/tolerance_pp` | 1.112 | 0.216 | DATA_ADVANCED |  |
| `/family_coherence/receipt/elapsed_sec` | 1083.5 | 810.0 | CLOCK |  |
| `/family_coherence/signflip/arms/0/cells_positive` | 5 | 6 | DATA_ADVANCED |  |
| `/family_coherence/signflip/arms/0/sign_cells` | 12 | 11 | DATA_ADVANCED |  |
| `/family_coherence/signflip/arms/4/cells_positive` | 7 | 12 | DATA_ADVANCED |  |
| `/family_coherence/signflip/n_reject` | 5 | 4 | DATA_ADVANCED |  |
| `/fleet/rows/0/age_h` | 298.32 | 313.76 | CLOCK |  |
| `/fleet/rows/1/age_h` | 761.49 | 776.92 | CLOCK |  |
| `/fleet/rows/2/age_h` | 0.89 | 0.56 | CLOCK |  |
| `/forward/bars` | 27 | 28 | DATA_ADVANCED |  |
| `/forward/nav` | 0.9952583969 | 0.994565338 | DATA_ADVANCED |  |
| `/forward/since_inception_pct` | -0.4742 | -0.5435 | DATA_ADVANCED |  |
| `/gap/elapsed_sec` | 90.0 | 101.3 | CLOCK |  |
| `/k_gap/account_base_gap_cny` | 25358.1 | 25290.1 | DATA_ADVANCED |  |
| `/money_cny/benchmark_annual_cny` | 29400.0 | 29000.0 | DATA_ADVANCED |  |
| `/money_cny/excess_annual_cny` | 92000.0 | 92100.0 | DATA_ADVANCED |  |
| `/money_cny/expected_annual_cny` | 121400.0 | 121100.0 | DATA_ADVANCED |  |
| `/next_decision_bars` | 7 | 6 | DATA_ADVANCED |  |
| `/order/0/amount_cny` | 86278.6 | 86241.6 | DATA_ADVANCED |  |
| `/order/0/lots` | 673 | 678 | DATA_ADVANCED |  |
| `/order/0/price` | 1.282 | 1.272 | DATA_ADVANCED |  |
| `/order/0/shares` | 67300 | 67800 | DATA_ADVANCED |  |
| `/order/1/amount_cny` | 86300.8 | 86253.9 | DATA_ADVANCED |  |
| `/order/1/lots` | 724 | 723 | DATA_ADVANCED |  |
| `/order/1/price` | 1.192 | 1.193 | DATA_ADVANCED |  |
| `/order/1/shares` | 72400 | 72300 | DATA_ADVANCED |  |
| `/order/2/amount_cny` | 86226.3 | 86310.0 | DATA_ADVANCED |  |
| `/order/2/lots` | 447 | 450 | DATA_ADVANCED |  |
| `/order/2/price` | 1.929 | 1.918 | DATA_ADVANCED |  |
| `/order/2/shares` | 44700 | 45000 | DATA_ADVANCED |  |
| `/order/3/amount_cny` | 86280.2 | 86232.4 | DATA_ADVANCED |  |
| `/order/3/lots` | 778 | 772 | DATA_ADVANCED |  |
| `/order/3/price` | 1.109 | 1.117 | DATA_ADVANCED |  |
| `/order/3/shares` | 77800 | 77200 | DATA_ADVANCED |  |
| `/order/4/amount_cny` | 86254.0 | 86273.0 | DATA_ADVANCED |  |
| `/order/4/lots` | 505 | 506 | DATA_ADVANCED |  |
| `/order/4/price` | 1.708 | 1.705 | DATA_ADVANCED |  |
| `/order/4/shares` | 50500 | 50600 | DATA_ADVANCED |  |
| `/positions/accrual/rf_missing_bars` | 0 | 1 | DATA_ADVANCED |  |
| `/positions/accrual/rows` | 0 | 1 | DATA_ADVANCED |  |
| `/positions/accrual/written` | 0 | 1 | DATA_ADVANCED |  |
| `/positions/next_order_base/risk_book_cny` | 431339.9 | 430718.5 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159519/last_pct` | 0.4115 | -0.4372 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159519/median_pct` | -0.84 | -0.8355 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159519/n_obs` | 27 | 28 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159655/last_pct` | 7.3106 | 9.0755 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159655/median_pct` | 7.428 | 7.4456 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159655/n_obs` | 25 | 26 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159655/nav_prev_rows` | 19 | 20 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/159655/nav_prev_share_pct` | 76.0 | 76.92 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/510760/last_pct` | 2.1188 | 0.1797 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/510760/median_pct` | -0.0861 | -0.0851 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/510760/n_obs` | 27 | 28 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/512040/last_pct` | 0.7182 | 0.0504 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/512040/median_pct` | -0.0584 | -0.0502 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/512040/n_obs` | 27 | 28 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/513690/last_pct` | -0.6361 | -1.3959 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/513690/median_pct` | -0.8345 | -0.9083 | DATA_ADVANCED |  |
| `/premium_leak/nav_ruler_history/513690/n_obs` | 27 | 28 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/above_own_median_pp` | -1.0848 | -0.5798 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/last_pct` | -0.9406 | -0.4372 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/last_pctile` | 8.29 | 26.37 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/last_rank` | 719 | 578 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/median_pct` | 0.1442 | 0.1426 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/n_obs` | 784 | 785 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/p10_pct` | -0.9029 | -0.902 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159519/p90_pct` | 1.5102 | 1.5088 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/above_own_median_pp` | 6.2562 | 7.1183 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/last_pct` | 7.5077 | 8.383 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/last_pctile` | 93.66 | 95.98 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/last_rank` | 63 | 40 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/median_pct` | 1.2515 | 1.2647 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/n_obs` | 993 | 995 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/p10_pct` | -0.641 | -0.6376 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/159655/p90_pct` | 6.4317 | 6.4415 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/above_own_median_pp` | 0.2775 | 0.1705 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/last_pct` | 0.2868 | 0.1797 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/last_pctile` | 95.29 | 87.39 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/last_rank` | 71 | 190 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/n_obs` | 1506 | 1507 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/p10_pct` | -0.1671 | -0.167 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/510760/p90_pct` | 0.2147 | 0.2146 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/above_own_median_pp` | 0.2634 | 0.1025 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/last_pct` | 0.2112 | 0.0504 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/last_pctile` | 95.46 | 75.08 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/last_rank` | 87 | 478 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/n_obs` | 1917 | 1918 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/p10_pct` | -0.2712 | -0.2711 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/512040/p90_pct` | 0.1452 | 0.1451 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/above_own_median_pp` | -1.1052 | -1.3272 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/last_pct` | -1.1737 | -1.3959 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/last_pctile` | 7.23 | 3.35 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/last_rank` | 1244 | 1297 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/median_pct` | -0.0685 | -0.0687 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/n_obs` | 1341 | 1342 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/p10_pct` | -1.0493 | -1.0619 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler/513690/p90_pct` | 1.1929 | 1.1921 | DATA_ADVANCED |  |
| `/premium_leak/own_ruler_summary/revert_to_own_median_cny` | -946.7 | -945.13 | DATA_ADVANCED |  |
| `/premium_leak/stress/if_premium_reverts_to_own_median_cny` | 946.7 | 945.13 | DATA_ADVANCED |  |
| `/premium_leak/stress/if_premium_reverts_to_own_median_pct_of_nav` | 0.0947 | 0.0945 | DATA_ADVANCED |  |
| `/same_beta_benchmark/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/same_beta_benchmark/cagr` | 0.0294 | 0.029 | DATA_ADVANCED |  |
| `/same_beta_benchmark/sharpe` | 0.771 | 0.76 | DATA_ADVANCED |  |
| `/same_beta_benchmark/vol` | 0.0382 | 0.0381 | DATA_ADVANCED |  |
| `/stress/n_days` | 5291 | 5292 | DATA_ADVANCED |  |
| `/ticket_book/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/ticket_book/cagr` | 0.1214 | 0.1211 | DATA_ADVANCED |  |
| `/ticket_book/sharpe` | 1.651 | 1.647 | DATA_ADVANCED |  |
| `/ticket_book/vol` | 0.0736 | 0.0735 | DATA_ADVANCED |  |
| `/vs_basket/basket_nav` | 0.9694406787 | 0.9687967062 | DATA_ADVANCED |  |
| `/vs_basket/book_nav` | 0.9952583969 | 0.994565338 | DATA_ADVANCED |  |
| `/vs_basket/excess_pp` | 2.6632 | 2.6599 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/1y` | 23.46 | 23.453 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/2y` | 16.589 | 16.584 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/3y` | 13.545 | 13.541 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/6m` | 33.178 | 33.168 | DATA_ADVANCED |  |
| `/vs_basket/horizon/years_for_80pct_power/pre-2020 measured alpha (single arm)` | 133.6 | 133.5 | DATA_ADVANCED |  |
| `/window_label/identity/the full-window cell's own window reproduces the ticket/measured_pp` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/window_label/identity/the full-window cell's own window reproduces the ticket/published_pp` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/window_label/rows/printed_under_full_header/bars` | 704 | 705 | DATA_ADVANCED |  |
| `/window_label/rows/printed_under_full_header/cagr_pp` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/window_label/rows/printed_under_full_header/sharpe` | 1.651 | 1.647 | DATA_ADVANCED |  |
| `/window_label/rows/same_book_full_window/bars` | 1546 | 1547 | DATA_ADVANCED |  |
| `/window_label/rows/same_book_full_window/cagr_pp` | 7.6 | 7.59 | DATA_ADVANCED |  |
| `/window_label/rows/same_book_full_window/sharpe` | 1.326 | 1.324 | DATA_ADVANCED |  |
| `/window_label/table_row/full/cagr_pct` | 7.6 | 7.59 | DATA_ADVANCED |  |
| `/window_label/table_row/full/sharpe` | 1.326 | 1.324 | DATA_ADVANCED |  |
| `/window_label/table_row/full_window_bars` | 1546 | 1547 | DATA_ADVANCED |  |
| `/window_label/table_row/oos/cagr_pct` | 12.14 | 12.11 | DATA_ADVANCED |  |
| `/window_label/table_row/oos/sharpe` | 1.651 | 1.647 | DATA_ADVANCED |  |
| `/window_label/table_row/short_window_bars` | 704 | 705 | DATA_ADVANCED |  |
| `/window_label/verdict/gap_pp` | 4.54 | 4.52 | DATA_ADVANCED |  |

## 今天没有了的数（27 个，列前 40）

- `/executed/actions/0/amount_cny`
- `/executed/actions/0/lots`
- `/executed/actions/0/price`
- `/executed/actions/1/amount_cny`
- `/executed/actions/1/lots`
- `/executed/actions/1/price`
- `/executed/bought_cny`
- `/executed/holdings_after/0/amount_cny`
- `/executed/holdings_after/0/lots`
- `/executed/holdings_after/0/price`
- `/executed/holdings_after/1/amount_cny`
- `/executed/holdings_after/1/lots`
- `/executed/holdings_after/1/price`
- `/executed/holdings_after/2/amount_cny`
- `/executed/holdings_after/2/lots`
- `/executed/holdings_after/2/price`
- `/executed/holdings_after/3/amount_cny`
- `/executed/holdings_after/3/lots`
- `/executed/holdings_after/3/price`
- `/executed/holdings_after/4/amount_cny`
- `/executed/holdings_after/4/lots`
- `/executed/holdings_after/4/price`
- `/executed/lot_residue_cny`
- `/executed/risk_book_after_cny`
- `/executed/risk_book_before_cny`
- `/executed/sold_cny`
- `/positions/next_order_base/arrival_actions`

## 今天新出现的数（51 个）落在这几块上

- `/band_ruler/panels`
- `/derisk/instrument`
- `/derisk/n_phases`
- `/live_quote/quote_symbols`
- `/positions/accrual`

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
