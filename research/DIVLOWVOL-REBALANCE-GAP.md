# 换仓拖了，代价是多少 · 2026-12-04

> 两张已发布名单在同一窗口上的机械对比（零判据零记账）· 窗口 **2026-12-01 → 2026-12-04**（4 个交易日）

## 一句话

- 这段延误让这本书**少赚 0.30pp**：同一窗口里新名单 **-0.93%**、旧名单 **-1.24%**。

## 两张名单，同一个窗口

| | 旧名单（2026-11-27 发布） | 新名单（2026-12-02 发布） |
|---|---|---|
| 规则发射 bar | 2026-11-02 | **2026-12-01** |
| 持仓数 | 20 | 20 |
| 这段收益 | -1.24% | **-0.93%** |
| 同一窗口超额（vs 全市场等权 -2.20%，3149 只） | +0.97pp | **+1.27pp** |

## 换了什么（换入 6 / 换出 6，单边换手 30.0%）

- 换入 6 只，这段平均 **-1.23%**：002004 -2.93%、600351 -2.95%、600861 -2.10%、603111 +0.54%、603801 +0.61%、603833 -0.57%
- 换出 6 只，这段平均 **-2.25%**：002233 -5.07%、002749 -8.75%、002867 +4.22%、300406 -1.06%、600983 -1.99%、601717 -0.83%

## 两个时钟（不要合成一个）

- **规则发射 bar = 2026-12-01**：冻结规则只看到这一天（含）之前的数据，排序本身没有前视。
- **读者能进场的 bar = 2026-12-03**：名单是今天才落盘的，所以按「名单公布后的第一根 bar」口径，前向时钟还没开始。
- 结论：上表算的是**「准时换仓会怎样」的反事实**（`counts_for_reader: false`），不是前向实绩；前向实绩从读者进场 bar 起另行起算。

## 口径（读数字前先读这段）

- `panel`：data/astock_daily/per (sina qfq -- dividends embedded in the return)
- `window`：signal bar of the newer list .. panel cutoff, same bars for both lists
- `weights`：as published, equal weight, unbuyable names carried as cash 0%
- `cost`：none applied (readout of two published lists, not a backtest)
- `timing`：the rule ranks on the signal bar only; no data after it enters the order

- 零收益宣称：本件是研究读数，不构成投资建议；自动实盘开闸仍须月界窗 + CEO 唯一门。

出处：`results/divlowvol_rebalance_gap.json`（本页由 `scripts/divlowvol_rebalance_gap.py run` 生成；`check` 子命令会重推这段算术并逐位对账）。

