# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-07，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-07T18:15:59+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 71.45%、年化 11.32%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 10.95 | 68.71 | -1.29 | -0.37 | 0.71 | -6.56 | 0.28 | 1.00 |
| N3_R20_10bp | 10.29 | 74.39 | +4.39 | -1.03 | 0.71 | -1.87 | 0.28 | 1.09 |
| N3_R40_10bp | 5.85 | 96.59 | +26.59 | -5.47 | 0.57 | -5.86 | 0.28 | 1.15 |
| N5_R10_10bp | 12.51 | 66.65 | -3.35 | +1.19 | 0.71 | -3.01 | 0.38 | 0.94 |
| N5_R20_10bp | 11.32 | 71.45 | +1.45 | +0.00 | 1.00 | 0.27 | 0.38 | 1.07 |
| N5_R40_10bp | 6.63 | 75.84 | +5.84 | -4.69 | 0.71 | -4.19 | 0.38 | 1.13 |
| N8_R10_10bp | 12.60 | 73.47 | +3.47 | +1.28 | 0.71 | -2.54 | 0.61 | 0.91 |
| N8_R20_10bp | 10.51 | 76.66 | +6.66 | -0.81 | 0.86 | -0.47 | 0.61 | 1.01 |
| N8_R40_10bp | 6.47 | 78.03 | +8.03 | -4.85 | 0.57 | -2.43 | 0.61 | 1.11 |
| N12_R10_10bp | 12.01 | 74.33 | +4.33 | +0.69 | 0.71 | -1.43 | 1.88 | 0.82 |
| N12_R20_10bp | 9.46 | 76.91 | +6.91 | -1.86 | 0.86 | -1.75 | 1.88 | 0.93 |
| N12_R40_10bp | 6.46 | 80.69 | +10.69 | -4.86 | 0.71 | -7.18 | 1.88 | 1.05 |

**过线的格：N3_R10_10bp** —— 年化 10.95%（相对对照 -0.37 pp），top-2 68.71%（低于线 1.29 pp），容量 0.28 亿（门槛 0.20 亿），当前持仓 515300/512040/515020。
**过线的格：N5_R10_10bp** —— 年化 12.51%（相对对照 +1.19 pp），top-2 66.65%（低于线 3.35 pp），容量 0.38 亿（门槛 0.20 亿），当前持仓 515300/512040/515020/512820/159887。


## 差距的两种货币

同一句「差 1.45 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **3.93 pp**（相对砍 9.13%）其余年份不动；
- **或者**让未完成的一年（2026，0.27%）多赚 **1.68 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
