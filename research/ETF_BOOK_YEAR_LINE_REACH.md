# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-12-01，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-12-01T20:38:21+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 70.94%、年化 11.45%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 10.88 | 69.19 | -0.81 | -0.57 | 0.71 | -7.12 | 0.45 | 1.00 |
| N3_R20_10bp | 10.40 | 73.89 | +3.89 | -1.05 | 0.71 | -1.87 | 0.45 | 1.09 |
| N3_R40_10bp | 5.94 | 95.42 | +25.42 | -5.51 | 0.57 | -5.35 | 0.45 | 1.15 |
| N5_R10_10bp | 12.49 | 66.88 | -3.12 | +1.04 | 0.71 | -3.32 | 0.97 | 0.94 |
| N5_R20_10bp | 11.45 | 70.94 | +0.94 | +0.00 | 1.00 | 0.86 | 0.97 | 1.07 |
| N5_R40_10bp | 6.79 | 74.41 | +4.41 | -4.66 | 0.71 | -3.30 | 0.97 | 1.13 |
| N8_R10_10bp | 12.60 | 73.66 | +3.66 | +1.15 | 0.71 | -2.77 | 1.18 | 0.91 |
| N8_R20_10bp | 10.61 | 76.19 | +6.19 | -0.84 | 1.00 | 0.01 | 1.18 | 1.01 |
| N8_R40_10bp | 6.64 | 76.35 | +6.35 | -4.81 | 0.57 | -2.11 | 1.18 | 1.11 |
| N12_R10_10bp | 11.95 | 74.80 | +4.80 | +0.50 | 0.71 | -1.50 | 1.31 | 0.82 |
| N12_R20_10bp | 9.56 | 76.40 | +6.40 | -1.89 | 0.86 | -1.75 | 1.31 | 0.93 |
| N12_R40_10bp | 6.59 | 79.33 | +9.33 | -4.86 | 0.71 | -7.18 | 1.31 | 1.05 |

**过线的格：N3_R10_10bp** —— 年化 10.88%（相对对照 -0.57 pp），top-2 69.19%（低于线 0.81 pp），容量 0.45 亿（门槛 0.20 亿），当前持仓 510760/510980/512040。
**过线的格：N5_R10_10bp** —— 年化 12.49%（相对对照 +1.04 pp），top-2 66.88%（低于线 3.12 pp），容量 0.97 亿（门槛 0.20 亿），当前持仓 510760/510980/512040/510210/515300。


## 差距的两种货币

同一句「差 0.94 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **2.56 pp**（相对砍 5.94%）其余年份不动；
- **或者**让未完成的一年（2026，0.86%）多赚 **1.10 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
