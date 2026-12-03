# 分钟级日内动量：付完成本还剩什么

generated 2026-12-03T18:47:14+0800 | 证据截止 2026-12-02 | 判决 **NO_EDGE_AFTER_COST**

来源：`research/WORK-BANK.json` 的 `minute_intraday_momentum_payoff` 卡（r2429 反转筛查发现符号相反后衍生）。判据在跑前冻结：净 bp/块 > 0 且置换 p ≤ 0.05 且 ≥3/5 标的同向。任一门槛以上仍为负 = 判死整个日内动量家族。

## 读数

净 bp/块 = 毛 − 2×单边成本。最后一列是同一格改用**当日去均值**重算的净 bp：两列符号相反时，说明这一格的方向取决于「漂移怎么算」，不是块序里有什么信息。

| 块长 | 门槛 | 每股净 bp/块（范围） | 最优 p | 当日去均值后净 bp（范围） |
|---|---|---|---|---|
| 15 | 0.0σ | -5.83 .. -4.17 | 0.193 | -9.37 .. -6.30 |
| 15 | 0.5σ | -5.35 .. -3.06 | 0.160 | -9.39 .. -6.28 |
| 15 | 1.0σ | -4.82 .. +0.56 | 0.102 | -9.71 .. -5.87 |
| 30 | 0.0σ | -8.54 .. -3.91 | 0.076 | -18.33 .. -6.38 |
| 30 | 0.5σ | -4.84 .. +2.62 | 0.278 | -17.22 .. -8.86 |
| 30 | 1.0σ | -5.28 .. +8.33 | 0.183 | -21.23 .. -10.19 |
| 60 | 0.0σ | +0.51 .. +52.94 | 0.028 | -23.10 .. -10.70 |
| 60 | 0.5σ | -6.46 .. +59.34 | 0.034 | -34.14 .. -15.86 |
| 60 | 1.0σ | +34.78 .. +48.53 | 0.012 | -33.52 .. -26.47 |

## 翻转证据

**5 个标的至少有一格在两种去均值口径下符号相反**（510050, 510300, 510500, 512100, 588000）。60 分钟块最明显：滞后漂移口径下 588000 是 +52.94bp/块，当日去均值口径下是 −18.17bp/块。

这不是「两种口径谁更保守」的问题。60 分钟一天只有 4 块，一块大涨就会把那天的均值拉高，其余三块因此看起来都偏负——当日去均值在块数这么少时会**凭空造出负自相关**；反过来，滞后漂移去不掉样本期内随时间变化的趋势（50 天里含一段强单边行情），于是把趋势算成了动量。两边都不可信，符号一致才算证据，这里不一致。

## 为什么成本列不是唯一的问题

宽基股票 ETF（510050/510300/510500/512100/588000）是 **T+1**：同一场内买不进又卖不出，所以「15 分钟一块、每块换向」这种轮转在物理上就不可执行，净 bp 再正也拿不到。只有货币（511010/511880/511990）、跨境（513100）和黄金（518880）是 T+0，而这几只在面板里只有约 8 个完整交易日，不足以当证据。

## 约束

- five equity ETFs carry 50 complete sessions (2026-09-15 forward, not a multi-year sample); the money/cross-border/gold legs carry ~8 sessions and are reported for completeness, not as evidence
- sigma is lagged 20 sessions so the gate never sees the day it trades; the first 20 sessions of each symbol are therefore not traded
- one round trip per block is the card's assumption; it is aggressive for 15-minute blocks and that is exactly why the net column, not the gross, is the one to read
- with 60-minute blocks one of the three adjacent pairs straddles the 90-minute lunch break (10:30-11:30 -> 13:00-14:00), so that arm mixes drift with a gap, not with continuation; the longer the block the larger that share
- block length is not a free parameter once the sample is 50 sessions: 60-minute blocks leave only 80-90 adjacent pairs per symbol, which is below what the card's 3pp target needs (MDE on 80 pairs of ~55bp blocks is far wider than 3pp)
- the permutation null only breaks ordering inside a day; cross-day regime persistence is not addressed
- the loader had a lunch-length bug until r2430 (120 instead of 90 wall minutes, so the whole PM half shifted 30 minutes early and overwrote the AM tail); every minute-panel number published before r2430 must be re-run before it is cited

