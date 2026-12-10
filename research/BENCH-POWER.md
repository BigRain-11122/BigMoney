# 这些「负结论」到底有多硬（统计功效）

目标可下注边际：5.0pp/年 · 95% 双侧 · generated 2026-12-10T12:22:39+08:00

| 格子 | 臂 | 年数 | 年化波动 | 观测年化 | 可检出下限(MDE) | 检出 5pp 需要年数 | 读数 |
|---|---|---|---|---|---|---|---|
| fut_trend | tsmom | 9.73 | 13.64 | 6.38 | 8.57 | 28.6 | UNPOWERED_AT_OWN_NOISE |
| fut_trend | ma_cross | 9.73 | 13.62 | 13.55 | 8.56 | 28.5 | UNDERPOWERED_FOR_5PP |
| fut_trend | donchian | 9.73 | 13.77 | -2.21 | 8.65 | 29.1 | UNPOWERED_AT_OWN_NOISE |
| fut_trend | reversal | 9.73 | 13.66 | -0.26 | 8.59 | 28.7 | UNPOWERED_AT_OWN_NOISE |
| fut_trend | xs_mom | 9.73 | 15.28 | 4.24 | 9.6 | 35.9 | UNPOWERED_AT_OWN_NOISE |
| fut_trend | buy_and_hold | 9.73 | 14.52 | 13.14 | 9.13 | 32.4 | UNDERPOWERED_FOR_5PP |
| bond_curve | T-TF:zrev | 9.84 | 4.14 | 1.71 | 2.59 | 2.6 | UNPOWERED_AT_OWN_NOISE |
| bond_curve | T-TF:trend | 9.84 | 4.34 | -1.79 | 2.71 | 2.9 | UNPOWERED_AT_OWN_NOISE |
| bond_curve | T-TS:zrev | 8.26 | 5.48 | -1.17 | 3.74 | 4.6 | UNPOWERED_AT_OWN_NOISE |
| bond_curve | T-TS:trend | 8.26 | 5.51 | -1.85 | 3.76 | 4.7 | UNPOWERED_AT_OWN_NOISE |
| bond_curve | TF-TS:zrev | 8.26 | 3.87 | -0.78 | 2.64 | 2.3 | UNPOWERED_AT_OWN_NOISE |
| bond_curve | TF-TS:trend | 8.26 | 3.95 | -3.55 | 2.69 | 2.4 | POWERED |
| bond_curve | long_duration | 9.84 | 8.7 | 5.77 | 5.44 | 11.6 | UNDERPOWERED_FOR_5PP |
| astock_lowvol | lowvol | 10.19 | 17.29 | 6.12 | 10.62 | 45.9 | UNPOWERED_AT_OWN_NOISE |
| astock_lowvol | excess_vs_equal_weight | 10.19 | 10.06 | 0.93 | 6.18 | 15.6 | UNPOWERED_AT_OWN_NOISE |
| bond_defensive | bond_leg | 9.84 | 7.87 | 5.01 | 4.92 | 9.5 | POWERED |

## 怎么读这张表

- **MDE** = 1.96 × 年化波动 ÷ √年数。它是这个样本能分辨的最小年化差。
- 若观测值落在 ±MDE 内（UNPOWERED_AT_OWN_NOISE），只能说「没看见」，不能说「不存在」。
- 若 MDE > 5pp（UNDERPOWERED_FOR_5PP），这条线要么换更长样本，要么这个样本永远回答不了。
- 这一条是本轮最重要的产出：它决定了下一格该不该排队，而不是「跑得多不多」。
