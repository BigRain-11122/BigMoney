# 隔夜差：同一根 bar 上，这页动了哪些数（r1761）

- 比较：`LIVE-BOOK-20261210.json` → `LIVE-BOOK-20261211.json`
- 价格依据：2026-12-11（前一天 2026-12-10）｜数据截止：2026-12-11（前一天 2026-12-10）
- 判决：**DATA_ADVANCED**

## 一句话
两天**不是同一根 bar**（2026-12-10 → 2026-12-11），数据推进了，先分不清“数据动”和“口径动”；这一面在数据日推进的隔夜不给任何指控，只记录 **125** 个位移与 **1** 个新增叶子。

## 动的数（全部 125 个）

| 数字 | 昨天 | 今天 | 判读 | 依据 |
|---|---|---|---|---|
| `/ahead_day_weight/one_book_day/n_shared_leaves` | 24199 | 24154 | DATA_ADVANCED |  |
| `/authority/owner_silent_h` | 540.5 | 551.3 | CLOCK |  |
| `/book_amount_cny` | 401693.6 | 401918.8 | DATA_ADVANCED |  |
| `/carry_regime/base/cash_share` | 0.5654 | 0.5653 | DATA_ADVANCED |  |
| `/carry_regime/base/flat_today_pct` | 11.81 | 11.78 | DATA_ADVANCED |  |
| `/carry_regime/base/observed_pct` | 12.03 | 11.99 | DATA_ADVANCED |  |
| `/carry_regime/base/pp_per_100bp` | 0.332 | 0.317 | DATA_ADVANCED |  |
| `/carry_regime/base/vol_pct` | 7.33 | 7.32 | DATA_ADVANCED |  |
| `/carry_regime/base/zero_pct` | 10.99 | 10.95 | DATA_ADVANCED |  |
| `/carry_regime/cash_rates/today_bar_lag` | 0 | 1 | DATA_ADVANCED |  |
| `/carry_regime/identity/rebuilt_bars` | 712 | 713 | DATA_ADVANCED |  |
| `/carry_regime/identity/rebuilt_cagr` | 0.1203 | 0.1199 | DATA_ADVANCED |  |
| `/carry_regime/quote_lag` | 0 | 1 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/flat_today_pct` | 6.5 | 6.49 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/observed_pct` | 6.78 | 6.76 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/pp_per_100bp` | 0.422 | 0.407 | DATA_ADVANCED |  |
| `/carry_regime/rows/0/zero_pct` | 5.42 | 5.4 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/cash_share` | 0.5654 | 0.5653 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/flat_today_pct` | 11.81 | 11.78 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/observed_pct` | 12.03 | 11.99 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/pp_per_100bp` | 0.332 | 0.317 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/vol_pct` | 7.33 | 7.32 | DATA_ADVANCED |  |
| `/carry_regime/rows/1/zero_pct` | 10.99 | 10.95 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/flat_today_pct` | 17.24 | 17.18 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/observed_pct` | 17.38 | 17.32 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/vol_pct` | 10.98 | 10.97 | DATA_ADVANCED |  |
| `/carry_regime/rows/2/zero_pct` | 16.71 | 16.65 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/flat_today_pct` | 25.08 | 24.99 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/observed_pct` | 25.1 | 25.01 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/vol_pct` | 16.27 | 16.26 | DATA_ADVANCED |  |
| `/carry_regime/rows/3/zero_pct` | 25.05 | 24.96 | DATA_ADVANCED |  |
| `/cash_amount_cny` | 598306.4 | 598081.2 | DATA_ADVANCED |  |
| `/cash_handshake/cash_amount_cny` | 598306.4 | 598081.2 | DATA_ADVANCED |  |
| `/cash_handshake/worst_case_annual_cny` | 7509.0 | 7506.0 | DATA_ADVANCED |  |
| `/cash_ladder/cash_amount_cny` | 598306.4 | 598081.2 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_realized_1y` | 7757.0 | 7754.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/0/annual_cny_spot` | 7808.0 | 7805.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_realized_1y` | 6681.0 | 6679.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/1/annual_cny_spot` | 7628.0 | 7626.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_realized_1y` | 8554.0 | 8551.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/2/annual_cny_spot` | 7808.0 | 7805.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/3/annual_cny_realized_1y` | 8610.0 | 8607.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/3/annual_cny_spot` | 7748.0 | 7745.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/4/annual_cny_realized_1y` | 8724.0 | 8721.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/4/annual_cny_spot` | 7928.0 | 7925.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_realized_1y` | 8683.0 | 8679.0 | DATA_ADVANCED |  |
| `/cash_ladder/tenors/5/annual_cny_spot` | 7718.0 | 7715.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/annual_cny` | 10560.0 | 10556.0 | DATA_ADVANCED |  |
| `/cash_money/block/book_rate/gap_vs_spot_cny` | -2752.0 | -2751.0 | DATA_ADVANCED |  |
| `/cash_money/block/cash_amount_cny` | 598306.4 | 598081.2 | DATA_ADVANCED |  |
| `/cash_money/block/fee_cny_per_year` | 1454.0 | 1453.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/annual_cny` | 8021.0 | 8018.0 | DATA_ADVANCED |  |
| `/cash_money/block/mean_tail/net_annual_cny` | 6568.0 | 6565.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/annual_cny` | 7808.0 | 7805.0 | DATA_ADVANCED |  |
| `/cash_money/block/spot/net_annual_cny` | 6354.0 | 6352.0 | DATA_ADVANCED |  |
| `/cash_money/block/spread_vs_window_cny` | -4590.0 | -4584.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/annual_cny` | 12398.0 | 12389.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_annual_cny` | 10944.0 | 10935.0 | DATA_ADVANCED |  |
| `/cash_money/block/window/net_pct` | 1.8291 | 1.8284 | DATA_ADVANCED |  |
| `/cash_money/block/window/pct` | 2.0721 | 2.0714 | DATA_ADVANCED |  |
| `/cash_money/forward/cash_amount_cny` | 598306.4 | 598081.2 | DATA_ADVANCED |  |
| `/cash_yield/annual_cny` | 7808.0 | 7805.0 | DATA_ADVANCED |  |
| `/family_coherence/receipt/elapsed_sec` | 845.1 | 800.0 | CLOCK |  |
| `/forward/bars` | 35 | 36 | DATA_ADVANCED |  |
| `/forward/nav` | 0.996786719 | 0.995452375 | DATA_ADVANCED |  |
| `/forward/since_inception_pct` | -0.3213 | -0.4548 | DATA_ADVANCED |  |
| `/money_cny/benchmark_annual_cny` | 27700.0 | 27300.0 | DATA_ADVANCED |  |
| `/money_cny/expected_annual_cny` | 120300.0 | 119900.0 | DATA_ADVANCED |  |
| `/next_decision_bars` | 19 | 18 | DATA_ADVANCED |  |
| `/order/0/amount_cny` | 80341.8 | 80376.6 | DATA_ADVANCED |  |
| `/order/0/lots` | 658 | 654 | DATA_ADVANCED |  |
| `/order/0/price` | 1.221 | 1.229 | DATA_ADVANCED |  |
| `/order/0/shares` | 65800 | 65400 | DATA_ADVANCED |  |
| `/order/1/amount_cny` | 80368.2 | 80426.4 | DATA_ADVANCED |  |
| `/order/1/lots` | 738 | 744 | DATA_ADVANCED |  |
| `/order/1/price` | 1.089 | 1.081 | DATA_ADVANCED |  |
| `/order/1/shares` | 73800 | 74400 | DATA_ADVANCED |  |
| `/order/2/amount_cny` | 80205.6 | 80352.0 | DATA_ADVANCED |  |
| `/order/2/lots` | 276 | 279 | DATA_ADVANCED |  |
| `/order/2/price` | 2.906 | 2.88 | DATA_ADVANCED |  |
| `/order/2/shares` | 27600 | 27900 | DATA_ADVANCED |  |
| `/order/3/amount_cny` | 80360.0 | 80411.1 | DATA_ADVANCED |  |
| `/order/3/lots` | 656 | 649 | DATA_ADVANCED |  |
| `/order/3/price` | 1.225 | 1.239 | DATA_ADVANCED |  |
| `/order/3/shares` | 65600 | 64900 | DATA_ADVANCED |  |
| `/order/4/amount_cny` | 80418.0 | 80352.7 | DATA_ADVANCED |  |
| `/order/4/lots` | 780 | 787 | DATA_ADVANCED |  |
| `/order/4/price` | 1.031 | 1.021 | DATA_ADVANCED |  |
| `/order/4/shares` | 78000 | 78700 | DATA_ADVANCED |  |
| `/same_beta_benchmark/bars` | 712 | 713 | DATA_ADVANCED |  |
| `/same_beta_benchmark/cagr` | 0.0277 | 0.0273 | DATA_ADVANCED |  |
| `/same_beta_benchmark/sharpe` | 0.729 | 0.718 | DATA_ADVANCED |  |
| `/sibling_gap/immaterial_gain_cny` | 102.3 | 102.1 | DATA_ADVANCED |  |
| `/sibling_gap/label_family/2/gap_median_pp` | 0.0676 | 0.0677 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/amount_cny` | 80357.7 | 80205.6 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/label_gap_median_pp` | 0.0676 | 0.0677 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/days` | 1741 | 1742 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/gap_change_median_pp` | 0.0676 | 0.0677 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/half_split_mean_pp/0` | -93.76 | -93.5974 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/half_split_mean_pp/1` | -37.6069 | -37.3916 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/last_year_mean_pp` | -2.4413 | -2.2833 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/max_pp` | 0.1275 | 0.2626 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/mean_pp` | -65.6673 | -65.4945 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/median_pp` | -72.412 | -72.2749 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/min_pp` | -109.0037 | -108.8686 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/nav_base_offset_pp` | 0.3554 | 0.2203 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/sd_pp` | 37.7057 | 37.7276 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/share_days_positive` | 0.0017 | 0.0046 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/today_percentile` | 100.0 | 99.83 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/stats/today_z` | 1.745 | 1.739 | DATA_ADVANCED |  |
| `/sibling_gap/pairs/0/today_gain_cny` | 102.3 | 102.1 | DATA_ADVANCED |  |
| `/stress/n_days` | 5299 | 5300 | DATA_ADVANCED |  |
| `/ticket_book/bars` | 712 | 713 | DATA_ADVANCED |  |
| `/ticket_book/cagr` | 0.1203 | 0.1199 | DATA_ADVANCED |  |
| `/ticket_book/sharpe` | 1.642 | 1.637 | DATA_ADVANCED |  |
| `/ticket_book/vol` | 0.0733 | 0.0732 | DATA_ADVANCED |  |
| `/vs_basket/basket_nav` | 0.9672819108 | 0.9525503852 | DATA_ADVANCED |  |
| `/vs_basket/book_nav` | 0.996786719 | 0.995452375 | DATA_ADVANCED |  |
| `/vs_basket/excess_pp` | 3.0503 | 4.5039 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/1y` | 23.421 | 23.462 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/2y` | 16.561 | 16.59 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/3y` | 13.522 | 13.546 | DATA_ADVANCED |  |
| `/vs_basket/horizon/min_detectable_edge_pp/6m` | 33.122 | 33.181 | DATA_ADVANCED |  |
| `/vs_basket/horizon/years_for_80pct_power/in-window measured alpha (single arm)` | 15.0 | 15.1 | DATA_ADVANCED |  |
| `/vs_basket/horizon/years_for_80pct_power/pre-2020 measured alpha (single arm)` | 133.1 | 133.6 | DATA_ADVANCED |  |

## 今天没有了的数（539 个，列前 40）

- `/cost_depth_year/aggregate/cross_face_ladder/delta_pp/1`
- `/cost_depth_year/aggregate/cross_face_ladder/delta_pp/2`
- `/cost_depth_year/aggregate/cross_face_ladder/delta_pp/3`
- `/cost_depth_year/aggregate/gross_cagr_pct`
- `/cost_depth_year/aggregate/per_depth/1/cagr_pct`
- `/cost_depth_year/aggregate/per_depth/1/cost_pp`
- `/cost_depth_year/aggregate/per_depth/1/cost_pp_per_year`
- `/cost_depth_year/aggregate/per_depth/1/maxdd_pct`
- `/cost_depth_year/aggregate/per_depth/1/n_attributed`
- `/cost_depth_year/aggregate/per_depth/1/n_rebal`
- `/cost_depth_year/aggregate/per_depth/1/path_divergence_pp`
- `/cost_depth_year/aggregate/per_depth/1/sharpe`
- `/cost_depth_year/aggregate/per_depth/1/sum_gap`
- `/cost_depth_year/aggregate/per_depth/1/unpriced_trades`
- `/cost_depth_year/aggregate/per_depth/2/cagr_pct`
- `/cost_depth_year/aggregate/per_depth/2/cost_pp`
- `/cost_depth_year/aggregate/per_depth/2/cost_pp_per_year`
- `/cost_depth_year/aggregate/per_depth/2/maxdd_pct`
- `/cost_depth_year/aggregate/per_depth/2/n_attributed`
- `/cost_depth_year/aggregate/per_depth/2/n_rebal`
- `/cost_depth_year/aggregate/per_depth/2/path_divergence_pp`
- `/cost_depth_year/aggregate/per_depth/2/sharpe`
- `/cost_depth_year/aggregate/per_depth/2/sum_gap`
- `/cost_depth_year/aggregate/per_depth/2/unpriced_trades`
- `/cost_depth_year/aggregate/per_depth/3/cagr_pct`
- `/cost_depth_year/aggregate/per_depth/3/cost_pp`
- `/cost_depth_year/aggregate/per_depth/3/cost_pp_per_year`
- `/cost_depth_year/aggregate/per_depth/3/maxdd_pct`
- `/cost_depth_year/aggregate/per_depth/3/n_attributed`
- `/cost_depth_year/aggregate/per_depth/3/n_rebal`
- `/cost_depth_year/aggregate/per_depth/3/path_divergence_pp`
- `/cost_depth_year/aggregate/per_depth/3/sharpe`
- `/cost_depth_year/aggregate/per_depth/3/sum_gap`
- `/cost_depth_year/aggregate/per_depth/3/unpriced_trades`
- `/cost_depth_year/aggregate/worst_cell/cost_cny_per_1m`
- `/cost_depth_year/aggregate/worst_cell/cost_pp`
- `/cost_depth_year/aggregate/worst_cell/cost_pp_series`
- `/cost_depth_year/aggregate/worst_cell/k`
- `/cost_depth_year/aggregate/worst_cell/net_pct`
- `/cost_depth_year/aggregate/worst_cell/share_pct`

## 今天新出现的数（1 个）落在这几块上

- `/live_quote/quote_symbols`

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
