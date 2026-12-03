# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-02，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-02T19:46:24+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 70.71%、年化 11.48%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 10.95 | 68.80 | -1.20 | -0.53 | 0.71 | -6.66 | 0.79 | 1.00 |
| N3_R20_10bp | 10.42 | 73.75 | +3.75 | -1.06 | 0.71 | -1.87 | 0.79 | 1.09 |
| N3_R40_10bp | 6.00 | 94.66 | +24.66 | -5.48 | 0.57 | -5.00 | 0.79 | 1.15 |
| N5_R10_10bp | 12.59 | 66.42 | -3.58 | +1.11 | 0.71 | -2.70 | 1.05 | 0.94 |
| N5_R20_10bp | 11.48 | 70.71 | +0.71 | +0.00 | 1.00 | 1.13 | 1.05 | 1.07 |
| N5_R40_10bp | 6.83 | 73.96 | +3.96 | -4.65 | 0.71 | -3.01 | 1.05 | 1.13 |
| N8_R10_10bp | 12.68 | 73.23 | +3.23 | +1.20 | 0.71 | -2.24 | 1.22 | 0.91 |
| N8_R20_10bp | 10.65 | 75.90 | +5.90 | -0.83 | 1.00 | 0.31 | 1.22 | 1.01 |
| N8_R40_10bp | 6.68 | 75.93 | +5.93 | -4.80 | 0.57 | -2.11 | 1.22 | 1.11 |
| N12_R10_10bp | 12.01 | 74.43 | +4.43 | +0.53 | 0.71 | -1.43 | 1.63 | 0.82 |
| N12_R20_10bp | 9.60 | 76.10 | +6.10 | -1.88 | 0.86 | -1.75 | 1.63 | 0.93 |
| N12_R40_10bp | 6.63 | 78.87 | +8.87 | -4.85 | 0.71 | -7.18 | 1.63 | 1.05 |

**过线的格：N3_R10_10bp** —— 年化 10.95%（相对对照 -0.53 pp），top-2 68.80%（低于线 1.20 pp），容量 0.79 亿（门槛 0.20 亿），当前持仓 510760/510980/510210。
**过线的格：N5_R10_10bp** —— 年化 12.59%（相对对照 +1.11 pp），top-2 66.42%（低于线 3.58 pp），容量 1.05 亿（门槛 0.20 亿），当前持仓 510760/510980/510210/512040/513500。


## 差距的两种货币

同一句「差 0.71 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **1.94 pp**（相对砍 4.51%）其余年份不动；
- **或者**让未完成的一年（2026，1.13%）多赚 **0.83 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
