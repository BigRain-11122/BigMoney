# cb_gate_transfer_audit -- 这道闸量的是哪一本书

证据截止 2026-12-07；三个源面各自冻结（`results/cb_gate_hysteresis.json` / `cb_gate_band_census.json` / `cb_gate_floor_terminal.json` / `cb_gate_floor_funding.json` / `etf_nobond_vt.json`），本面只做对照与判词，不重跑任何引擎。

## 先说结论

- **判词 `GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK`**。
- 闸的门读的是 **cheapness percentile over the convertible-bond pool (cb_drawdown_anatomy.cheapness_series -> pct_series)**。
- 它量在 1066 只转债、4717 根 bar（2007-07-12 ~ 2026-12-07）的池子上；生产书 `nobond_vt08` 的输入是 six-factor cross-sectional rank (mom_12_1 / price_position / drawdown_60 / adx_14 positive, vol_60 / intraday_range negative) plus an 8% volatility target。
- 两本书的最深坑差得很远：闸的书 **-25.16%**，生产书 **-10.21%**；年化 **8.45%** vs **11.48%**。
- 闸在自己的书上早就判负了：`NO_BAND_PAYS_FOR_ITSELF`（0/78 格保险划算）与 `SIZING_NEVER_PREFERS_THE_BAND + KILL_WINDOW_IS_1.32PP_WIDE`。

## 对照表

| 维度 | 闸的书 | 生产书 | 同域？ | 为什么 |
|---|---|---|---|---|
| asset_domain | convertible-bond pool (1066 codes, 4717 bars) | ETF universe (nobond arms; cross-border legs included) | **否** | one book trades convertible bonds, the other trades ETFs |
| gate_input | cheapness percentile over the convertible-bond pool (cb_drawdown_anatomy.cheapness_series -> pct_series) | six-factor cross-sectional rank (mom_12_1 / price_position / drawdown_60 / adx_14 positive, vol_60 / intraday_range negative) plus an 8% volatility target | **否** | the gate reads a cheapness percentile that the production book has no such series for; scaling the line does not create the input |
| worst_hole | -25.16 | -10.21 | **否** | the gate was tuned on a book that digs roughly twice as deep |
| cagr_pct | 8.45 | 11.48 | **否** | different asset book, different return source |
| sharpe | 0.831 | 1.131 | **否** | different book |
| derisk_mechanism | valuation gate: cheapness pct >= 0.80 -> keep=0.25 | volatility target 8%% (position scaling on realised covariance) | **否** | two different de-risking levers; stacking them would be the same fact counted twice (r2432 family) |

## 两条出路（不是旋钮）

- **A. close the gate line and archive it** —— on its own book the gate is already judged negative (NO_BAND_PAYS_FOR_ITSELF / SIZING_NEVER_PREFERS_THE_BAND + KILL_WINDOW_IS_1.32PP_WIDE) and it has no production input。代价：nothing -- the faces stay readable, nothing needs burning again。
- **B. open a convertible-bond strategy line and keep the gate for it** —— the gate is a valuation gate on convertible bonds; that is the only book where its input exists。代价：a P1 signed ticket (CEO order O-1620 delegates non-major decisions); data + engine + prereg before any burn。

## 为什么这不是「参数没调好」

`gate_q=0.80` / `lookback=250` / `keep=0.25` 这三个数只有在「有一列转债便宜度分位」的时候才有意义。生产书上没有这一列，缩放到它的回撤尺度也不会凭空长出一列来（r2580 同族：长度不变性是统计量的性质，不是靠重采样能造出来的）。所以「把线画低一点装到 ETF 书上」这条路上没有任何东西可读。

## 本面不做什么

- 不选参数、不给推荐（r2289）。
- 不重跑引擎：所有读数来自已冻结的面，重跑只会得到同一批数。
- 不关闸、不删面：关线是 route A 的动作，归票面决策；本面只把事实钉住。
