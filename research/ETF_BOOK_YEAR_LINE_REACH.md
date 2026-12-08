# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-08，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-08T16:54:47+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 71.19%、年化 11.37%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 11.14 | 67.73 | -2.27 | -0.23 | 0.71 | -5.40 | 0.22 | 1.00 |
| N3_R20_10bp | 10.33 | 74.14 | +4.14 | -1.04 | 0.71 | -1.87 | 0.22 | 1.09 |
| N3_R40_10bp | 5.77 | 97.62 | +27.62 | -5.60 | 0.57 | -6.30 | 0.22 | 1.15 |
| N5_R10_10bp | 12.71 | 65.74 | -4.26 | +1.34 | 0.71 | -1.75 | 0.33 | 0.94 |
| N5_R20_10bp | 11.37 | 71.19 | +1.19 | +0.00 | 1.00 | 0.57 | 0.33 | 1.07 |
| N5_R40_10bp | 6.58 | 76.28 | +6.28 | -4.79 | 0.71 | -4.45 | 0.33 | 1.13 |
| N8_R10_10bp | 12.75 | 72.74 | +2.74 | +1.38 | 0.71 | -1.83 | 0.48 | 0.91 |
| N8_R20_10bp | 10.55 | 76.36 | +6.36 | -0.82 | 0.86 | -0.16 | 0.48 | 1.01 |
| N8_R40_10bp | 6.43 | 78.42 | +8.42 | -4.94 | 0.57 | -2.66 | 0.48 | 1.11 |
| N12_R10_10bp | 12.13 | 73.68 | +3.68 | +0.76 | 0.71 | -1.43 | 0.76 | 0.82 |
| N12_R20_10bp | 9.52 | 76.44 | +6.44 | -1.85 | 0.86 | -1.75 | 0.76 | 0.93 |
| N12_R40_10bp | 6.44 | 80.84 | +10.84 | -4.93 | 0.71 | -7.18 | 0.76 | 1.05 |

**过线的格：N3_R10_10bp** —— 年化 11.14%（相对对照 -0.23 pp），top-2 67.73%（低于线 2.27 pp），容量 0.22 亿（门槛 0.20 亿），当前持仓 512040/159207/159209。
**过线的格：N5_R10_10bp** —— 年化 12.71%（相对对照 +1.34 pp），top-2 65.74%（低于线 4.26 pp），容量 0.33 亿（门槛 0.20 亿），当前持仓 512040/159207/159209/562060/515300。


## 差距的两种货币

同一句「差 1.19 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **3.23 pp**（相对砍 7.50%）其余年份不动；
- **或者**让未完成的一年（2026，0.57%）多赚 **1.38 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
