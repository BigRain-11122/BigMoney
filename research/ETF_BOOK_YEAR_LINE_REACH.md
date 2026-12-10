# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-10，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-10T19:47:55+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_IN_SHAPE_NOT_IN_CAPACITY**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 70.81%、年化 11.43%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 11.13 | 67.74 | -2.26 | -0.30 | 0.71 | -5.42 | 0.14 | 1.00 |
| N3_R20_10bp | 10.42 | 73.54 | +3.54 | -1.01 | 0.71 | -1.87 | 0.14 | 1.09 |
| N3_R40_10bp | 5.81 | 96.95 | +26.95 | -5.62 | 0.57 | -6.01 | 0.14 | 1.15 |
| N5_R10_10bp | 12.68 | 65.82 | -4.18 | +1.25 | 0.71 | -1.88 | 0.12 | 0.94 |
| N5_R20_10bp | 11.43 | 70.81 | +0.81 | +0.00 | 1.00 | 1.01 | 0.12 | 1.07 |
| N5_R40_10bp | 6.60 | 76.00 | +6.00 | -4.83 | 0.71 | -4.28 | 0.12 | 1.14 |
| N8_R10_10bp | 12.72 | 72.86 | +2.86 | +1.29 | 0.71 | -1.83 | 0.09 | 0.91 |
| N8_R20_10bp | 10.59 | 76.08 | +6.08 | -0.84 | 1.00 | 0.12 | 0.09 | 1.01 |
| N8_R40_10bp | 6.42 | 78.48 | +8.48 | -5.01 | 0.57 | -2.70 | 0.09 | 1.12 |
| N12_R10_10bp | 12.06 | 73.97 | +3.97 | +0.63 | 0.71 | -1.43 | 0.14 | 0.82 |
| N12_R20_10bp | 9.57 | 76.09 | +6.09 | -1.86 | 0.86 | -1.75 | 0.14 | 0.93 |
| N12_R40_10bp | 6.44 | 80.81 | +10.81 | -4.99 | 0.71 | -7.18 | 0.14 | 1.05 |

**年度四面全过的格：N3_R10_10bp** —— top-2 67.74%（低于线 2.26 pp）、年化 11.13%，但一日容量 0.14 亿低于门的 0.20 亿：形状可达，尺寸不可达。
**年度四面全过的格：N5_R10_10bp** —— top-2 65.82%（低于线 4.18 pp）、年化 12.68%，但一日容量 0.12 亿低于门的 0.20 亿：形状可达，尺寸不可达。

这不是「没路」，是两条路各自缺一样东西：**缩短持有能救年份形状**（n=3、10 日调仓，top-2 降到 67.74%），但三只票吃不下 0.20 亿的门；**保持五只票**容量够，却只能在 10 日调仓下把 top-2 压到 65.82%（差 4.18 pp）。


## 差距的两种货币

同一句「差 0.81 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **2.22 pp**（相对砍 5.16%）其余年份不动；
- **或者**让未完成的一年（2026，1.01%）多赚 **0.95 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
