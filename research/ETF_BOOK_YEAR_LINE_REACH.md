# 年度线的可达性：冻结网格里有没有一个格子能过（etf_book_year_line_reach）

截至 2026-11-30，源面 results/etf_book_year_gate/YEAR-GATE.json（asof 2026-11-30T20:57:49+0800），线 = top-2 年份占年度收益之和 ≤ 70.00%。

**判词：REACHED_BY_A_CELL**（测了 12 个格子）

对照格（n=5, R=20, 10bp）重算得 top-2 = 71.35%、年化 11.37%，与已发布面逐位一致；网格只动选股宽度与调仓周期，成本与 8% 波动目标保持已采纳规则。

## 每一格

| 格 | 年化% | top-2% | 距线 pp | 相对对照年化 pp | 正年占比 | 最差年% | 容量亿 | 换手/边 |
|---|---|---|---|---|---|---|---|---|
| N3_R10_10bp | 10.92 | 69.02 | -0.98 | -0.45 | 0.71 | -6.92 | 0.19 | 1.00 |
| N3_R20_10bp | 10.34 | 74.30 | +4.30 | -1.03 | 0.71 | -1.87 | 0.19 | 1.09 |
| N3_R40_10bp | 5.86 | 96.64 | +26.64 | -5.51 | 0.57 | -5.88 | 0.19 | 1.15 |
| N5_R10_10bp | 12.50 | 66.85 | -3.15 | +1.13 | 0.71 | -3.29 | 0.53 | 0.94 |
| N5_R20_10bp | 11.37 | 71.35 | +1.35 | +0.00 | 1.00 | 0.38 | 0.53 | 1.07 |
| N5_R40_10bp | 6.73 | 74.97 | +4.97 | -4.64 | 0.71 | -3.65 | 0.53 | 1.13 |
| N8_R10_10bp | 12.61 | 73.64 | +3.64 | +1.24 | 0.71 | -2.75 | 0.67 | 0.91 |
| N8_R20_10bp | 10.54 | 76.67 | +6.67 | -0.83 | 0.86 | -0.47 | 0.67 | 1.01 |
| N8_R40_10bp | 6.58 | 77.04 | +7.04 | -4.79 | 0.57 | -2.11 | 0.67 | 1.11 |
| N12_R10_10bp | 11.97 | 74.71 | +4.71 | +0.60 | 0.71 | -1.43 | 1.05 | 0.82 |
| N12_R20_10bp | 9.48 | 76.96 | +6.96 | -1.89 | 0.86 | -1.75 | 1.05 | 0.93 |
| N12_R40_10bp | 6.53 | 80.08 | +10.08 | -4.84 | 0.71 | -7.18 | 1.05 | 1.05 |

**过线的格：N5_R10_10bp** —— 年化 12.50%（相对对照 +1.13 pp），top-2 66.85%（低于线 3.15 pp），容量 0.53 亿（门槛 0.20 亿），当前持仓 512040/513140/515650/510980/510760。


**年度过线但容量不够的格**（只列不推荐）：
- N3_R10_10bp：top-2 69.02%、年化 10.92%、容量 0.19 亿（低于 0.20 亿门槛）

## 差距的两种货币

同一句「差 1.35 pp 的年度之和」，换成年份就是：

- 让最好的一年（2025，+43.06%）退回 **3.67 pp**（相对砍 8.53%）其余年份不动；
- **或者**让未完成的一年（2026，0.38%）多赚 **1.57 pp**（到 1.96%），其余年份不动。

第二把更小，而且那是唯一还能变的年份：2026 到截止日仍未收年，线其实是在给一个未走完的年份定价。

## 诚实边界

- the control must reproduce the published face within 5e-05 on the share and 0.05 pp on CAGR; a failure refuses the page rather than printing a new world
- the line reads the net sum with the unfinished year included (the gate's own published definition); the full-years-only reading is higher, never lower
- the current year is unfinished at the cutoff, so the lift it needs is measured against a return that will still move
- a cell that passes the share can still fail capacity: this page moves the selection width, and a 3-name book concentrates the same money into fewer slots -- capacity at 5% participation is printed on the gate face, not here
