# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-04，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-07T17:50:24+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 70.66%、年化 11.48%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 10.94 | 68.81 | -1.19 | -0.54 | 0.71 | -6.69 | 0.21 | 1.00 |
| N3_R20_10bp | 10.48 | 73.34 | +3.34 | -1.00 | 0.86 | -1.87 | 0.21 | 1.09 |
| N3_R40_10bp | 5.96 | 95.05 | +25.05 | -5.52 | 0.57 | -5.18 | 0.21 | 1.15 |
| N5_R10_10bp | 12.60 | 66.33 | -3.67 | +1.12 | 0.71 | -2.58 | 0.37 | 0.94 |
| N5_R20_10bp | 11.48 | 70.66 | +0.66 | +0.00 | 1.00 | 1.18 | 0.37 | 1.07 |
| N5_R40_10bp | 6.78 | 74.44 | +4.44 | -4.70 | 0.71 | -3.32 | 0.37 | 1.13 |
| N8_R10_10bp | 12.69 | 73.16 | +3.16 | +1.21 | 0.71 | -2.13 | 0.54 | 0.91 |
| N8_R20_10bp | 10.69 | 75.62 | +5.62 | -0.79 | 1.00 | 0.59 | 0.54 | 1.01 |
| N8_R40_10bp | 6.63 | 76.41 | +6.41 | -4.85 | 0.57 | -2.11 | 0.54 | 1.11 |
| N12_R10_10bp | 12.01 | 74.38 | +4.38 | +0.53 | 0.71 | -1.43 | 0.93 | 0.82 |
| N12_R20_10bp | 9.63 | 75.79 | +5.79 | -1.85 | 0.86 | -1.75 | 0.93 | 0.93 |
| N12_R40_10bp | 6.60 | 79.18 | +9.18 | -4.88 | 0.71 | -7.18 | 0.93 | 1.05 |

**过线的格：N3_R10_10bp** —— 年化 10.94%（相对对照 -0.54 pp），top-2 68.81%（低于线 1.19 pp），容量 0.21 亿（门槛 0.20 亿），当前持仓 515300/512040/513140。
**过线的格：N5_R10_10bp** —— 年化 12.60%（相对对照 +1.12 pp），top-2 66.33%（低于线 3.67 pp），容量 0.37 亿（门槛 0.20 亿），当前持仓 515300/512040/513140/159207/515020。


## 差距的两种货币

同一句「差 0.66 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **1.82 pp**（相对砍 4.23%）其余年份不动；
- **或者**让未完成的一年（2026，1.18%）多赚 **0.78 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
