# 十个期货品种上的 50/200 均线趋势，在波动爬升时关掉仓位（组合风险代理进入近 250 日 80 分位以上即平仓），能不能在同样的风险下留下更多钱？

cell `fut_trend_volfilter` · type `filter_ab` · rule `ma_cross` · cutoff 2026-12-07 · **FILTER_NO_EFFECT**

| 臂 | 全期年化 | 夏普 | 回撤 | 样本外年化 | 前后半 | 剔除最好一年 | MDE | 可分辨? | 超额vs同口径基准 | 判决 |
|---|---|---|---|---|---|---|---|---|---|---|
| A_unfiltered | +9.05% | 0.754 | -26.21% | +18.78% | 4.01/14.32 | +14.27% | 5.65 | False | +3.23% (below MDE) | **UNINFORMATIVE_AT_TARGET** |
| B_filtered | +8.36% | 0.790 | -23.18% | +17.11% | 4.55/12.31 | +12.62% | 4.93 | True | +2.54% (below MDE) | **GO** |
| 同篮子买入持有 | +5.82% | 0.499 | -56.00% | +17.09% | — | — | — | — | — | BENCHMARK |

判据：{"min_dd_cut_frac": 0.2, "min_same_risk_gain_pp": 1.0, "min_live_frac": 0.5}

MDE = 1.96 × 年化波动 ÷ √年数；观测值落在这个范围内时，「没看见」不等于「不存在」。

## 过滤器 A/B（同风险口径）

- 触发：`vol_regime` {"kind": "vol_regime", "lookback": 250, "quantile": 0.8}
- 波动 +12.52% → +10.93%，回撤 -26.21% → -23.18%（削减 +11.56%）
- 把 B 按 1.145471× 杠杆拉回 A 的波动后，年化 +9.48%，对 A 的 +9.05% **同风险差 +0.43%**
- 有仓时间（平均在手腿数）A 4.7 → B 3.6；年换手 A 11.15 → B 21.5
- 判据：{"F1_cuts_dd": false, "F2_same_risk_better": false, "F3_not_just_cash": true, "F4_clears_own_mde": false} → **FILTER_NO_EFFECT**
- 诚实边界：the mask triggers on the cross-sectional mean of 60d per-product vols -- a proxy for the book's risk, not the book's own realised vol；the same-risk column is arithmetic (rescale_ann): it says what the calmer book would have earned at the other book's vol, not that the leverage was available
