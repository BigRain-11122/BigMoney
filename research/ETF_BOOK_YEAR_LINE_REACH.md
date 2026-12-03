# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-03，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-03T21:18:03+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 70.70%、年化 11.48%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 10.93 | 68.88 | -1.12 | -0.55 | 0.71 | -6.76 | 0.45 | 1.00 |
| N3_R20_10bp | 10.42 | 73.74 | +3.74 | -1.06 | 0.71 | -1.87 | 0.45 | 1.09 |
| N3_R40_10bp | 5.97 | 94.97 | +24.97 | -5.51 | 0.57 | -5.14 | 0.45 | 1.15 |
| N5_R10_10bp | 12.55 | 66.55 | -3.45 | +1.07 | 0.71 | -2.87 | 1.04 | 0.94 |
| N5_R20_10bp | 11.48 | 70.70 | +0.70 | +0.00 | 1.00 | 1.14 | 1.04 | 1.07 |
| N5_R40_10bp | 6.77 | 74.51 | +4.51 | -4.71 | 0.71 | -3.36 | 1.04 | 1.13 |
| N8_R10_10bp | 12.65 | 73.36 | +3.36 | +1.17 | 0.71 | -2.40 | 1.21 | 0.91 |
| N8_R20_10bp | 10.66 | 75.85 | +5.85 | -0.82 | 1.00 | 0.36 | 1.21 | 1.01 |
| N8_R40_10bp | 6.62 | 76.51 | +6.51 | -4.86 | 0.57 | -2.11 | 1.21 | 1.11 |
| N12_R10_10bp | 12.00 | 74.48 | +4.48 | +0.52 | 0.71 | -1.43 | 1.63 | 0.82 |
| N12_R20_10bp | 9.60 | 76.02 | +6.02 | -1.88 | 0.86 | -1.75 | 1.63 | 0.93 |
| N12_R40_10bp | 6.59 | 79.27 | +9.27 | -4.89 | 0.71 | -7.18 | 1.63 | 1.05 |

**过线的格：N3_R10_10bp** —— 年化 10.93%（相对对照 -0.55 pp），top-2 68.88%（低于线 1.12 pp），容量 0.45 亿（门槛 0.20 亿），当前持仓 510760/512040/510980。
**过线的格：N5_R10_10bp** —— 年化 12.55%（相对对照 +1.07 pp），top-2 66.55%（低于线 3.45 pp），容量 1.04 亿（门槛 0.20 亿），当前持仓 510760/512040/510980/510210/513500。


## 差距的两种货币

同一句「差 0.70 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **1.90 pp**（相对砍 4.42%）其余年份不动；
- **或者**让未完成的一年（2026，1.14%）多赚 **0.82 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
