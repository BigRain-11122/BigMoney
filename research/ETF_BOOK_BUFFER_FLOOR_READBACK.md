# 缓冲轴的第一个样本外点（r1355 bm-c）

面：`results/etf_book_buffer_floor_readback.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py --readback`｜臂面 `etf_book_phase_atlas_buffer_k30.json`｜cutoff 2026-10-29

r1354 用五个臂拟合出 **%+.3fpp / 单位 k**，再沿这条线外推到 k=7.79。本轮任务池交给自动续批器的第一张票正是 k=0.30——拟合区间 0.20→0.40 的中点，这条线从没见过的点。

| 读数 | 值 |
|---|---|
| 拟合预测 (k=0.30) | +0.387pp |
| 实测中位 | +0.762pp |
| 差 | +0.375pp (容差 0.178pp) |
| 拟合自身最大样本内残差 | 0.059pp |

判决：**REFUTED**

| n | R | 中位 CAGR | 基线 | Δ |
|---|---|---|---|---|
| 3 | 10 | +12.16pp | +10.53pp | +1.635pp |
| 3 | 20 | +9.76pp | +8.74pp | +1.015pp |
| 3 | 40 | +6.06pp | +6.62pp | -0.565pp |
| 5 | 10 | +12.31pp | +11.02pp | +1.290pp |
| 5 | 20 | +9.79pp | +9.01pp | +0.785pp |
| 5 | 40 | +8.06pp | +7.61pp | +0.455pp |
| 8 | 10 | +12.22pp | +11.48pp | +0.740pp |
| 8 | 20 | +10.00pp | +9.81pp | +0.185pp |
| 8 | 40 | +8.60pp | +7.71pp | +0.885pp |
| 12 | 10 | +11.64pp | +10.97pp | +0.665pp |
| 12 | 20 | +9.82pp | +9.16pp | +0.660pp |
| 12 | 40 | +8.37pp | +7.14pp | +1.225pp |

- the fit says +0.387pp at k=0.30 (slope +1.398, intercept -0.032)
- the harvested arm's own 12 cells say +0.762pp (median)
- gap +0.375pp against tolerance 0.178pp = 3.0x the fit's largest in-sample residual (0.059pp, floored at 0.05)
- cell spread of the same arm: -0.565 .. +1.635pp (12 cells), i.e. the median is not the book
- the line misses the point it never saw by more than its own residual band: the k the floor reports is an extrapolation with no support
