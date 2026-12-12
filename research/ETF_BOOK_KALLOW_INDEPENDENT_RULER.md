# k_allow 的第二条路：不先造书级上限

> 生成：2026-12-12T22:34:16+08:00 ｜ 证据截至：2026-12-11 ｜ 判词：`K_ALLOW_TWO_PATHS_AGREE`

## 一句话

在这本书、这个钱包（1,000,000 元）上，`k_allow` 由两条形状不同的算术各自算出，结果一致：**5.582325013**（约束来自 159758 的 2026-08-17）。

## 两条路各是什么

| 路 | 算法 | 结果 |
|---|---|---|
| A 先造上限 | `min_i(pct·min_amt_i/w_i)` 后乘 `k_now / 资本` | 5.582325013 |
| B 逐名直算 | `min_i(pct·min_amt_i·k_now /(w_i·资本))`，从不造上限 | 5.582325013 |

相对差 **0.000e+00**（门槛 1e-9，`k_allow` 一旦有两条路就不再是单声）。

## 读数

- 书：`n_hold=5`，设计权重 `k_now=0.402137`，票面权重和 `0.402135`
- 上限：13,881,650 元（绑定 159758 @ 2026-08-17）
- 这个钱包：`k_allow=5.582325013` → 可执行权重 `k_used=0.402137`、可投 402,137 元、现金 597,863 元

## 为什么这条面存在

r2826 的见证面把这根链上的 `strict_ceiling_cny` 从「一面四嘴」判成两根独立声音，但 `k_allow`（CEO 签字时决定「这个钱包能开多大仓位」的那个数）当时仍是单声。r2827 给了上限第二把尺子，r2828 把两张面接进冒烟；本面补上最后一块：`k_allow` 自己的第二条路。

## 诚实边界

- ADV is daily traded value, not an intraday depth model; the opening auction is assumed to carry the day's pace
- one-shot build: no prior position to sell, so this is not a rebalance cap
- the cash leg is excluded by weight > 0; a negative (short) weight would be dropped with it — this book does not take shorts on the invested legs
- k_now is consumed from the live-book ticket (the design weight); the same ticket prints weights_sum within one rounding step, and that gap is disclosed not judged

