# 涨停次日低开 >2%（T+1 约束下）· bm-c r2353

> 本页由 `scripts/limitup_gapdown_t1_rule.py --write` 渲染，读数全部来自
> `results/limitup_gapdown_t1_rule.json`。手改一位即 `--check` rc3。

- 面: `limitup_gapdown_t1_rule` · cutoff `2026-11-30` · 面板 8778 bars × 5221 symbols (19901219 → 20261203)
- 事件: close-at-limit at t, fillable open at t+1 (no one-word next day), gap open[t+1]/close[t]-1 < -2.0%
- 事件数 20479 · 对照数 20479 · 成本 13.041 bp/边 (26.082 bp 往返) · 臂 x1 / x3

## 结论

The census bucket is real but not spendable as published: same-session round trip nets +0.91% (illegal under T+1). Held overnight to the next open it nets -0.52% at cost x1 and -1.04% at cost x3; held one full session it nets -0.02%. An ordinary name that gapped the same nets -1.41% on the same overnight leg, so the limit-up label is worth +0.89pp. Daily-basket t=-0.64 (the per-event t was inflated by clustering). Verdict REJECT on G1_net_at_x1, G2_net_at_x3, G4_year_share, G5_drop_best_year.

## 三条腿（每个事件，扣两遍边成本）

| 腿 | 可执行性 | n | 净 x1 | 净 x3 | 中位 | 胜率 |
|---|---|---|---|---|---|---|
| 当日开→当日收 | NOT_EXECUTABLE | 20479 | +0.91% | +0.38% | -0.00% | 49.99% |
| 开→次日开 | EXECUTABLE | 20390 | -0.52% | -1.04% | -0.92% | 42.60% |
| 开→次日收 | EXECUTABLE | 20390 | -0.02% | -0.54% | -0.61% | 46.34% |

## 对照臂（同样缺口、当天没涨停的普通票）

| 腿 | n | 净 x1 | 净 x3 | 中位 |
|---|---|---|---|---|
| 当日开→当日收 | 20479 | -1.26% | -1.78% | -1.15% |
| 开→次日开 | 20424 | -1.41% | -1.93% | -1.27% |
| 开→次日收 | 20424 | -0.94% | -1.46% | -1.00% |

## 日篮子（每个交易日一篮子等权，t 才可信）

口径：有事件的交易日把全部资金投进当日篮子（等权、无杠杆），无事件日持现金；年化=日均×250，Sharpe 按全会话轴。**每个交易日等权**意味着 1990 年代只有几只票的日子与今天几百只的日子同权，所以年化一行对早期薄日子敏感——判词只用逐事件净额与逐年占比。

| 组合 | 年化 x1 | 年化 x3 | Sharpe x1 | 日 t (x1) | 最大回撤 x1 | 事件日 |
|---|---|---|---|---|---|---|
| 事件 · 开→次日开 | -5.89% | -67.39% | -0.108 | -0.64 | -100.00% | 4140 |
| 事件 · 开→次日收 | +50.62% | -10.89% | 0.77 | 4.57 | -97.55% | 4140 |
| 对照 · 开→次日开 | -6.66% | -36.11% | -0.205 | -1.22 | -99.53% | 1982 |
| 事件 · 当日开→当日收 | +157.90% | +96.20% | 3.304 | 19.58 | -53.69% | 4153 |

## 分代（以 20160101 为界·市场结构边界·非调参）

| 代 | 事件日 | 开→次日开 净 x1 | x3 | 年化 x1 | Sharpe | 日 t | 正收益年 | 开→次日收 x1 |
|---|---|---|---|---|---|---|---|---|
| pre_2016 | 5395 | +0.07% | -0.45% | +29.06% | 0.742 | 4.4 | 17/23 | +0.66% |
| post_2016 | 15084 | -0.73% | -1.25% | -34.95% | -0.932 | -5.52 | 0/11 | -0.26% |

## 逐年（事件 · 开→次日开 · x1）

| 年 | 事件日 | 年度合计 |
|---|---|---|
| 1991 | 3 | +15.884% |
| 1992 | 12 | +108.574% |
| 1993 | 10 | +31.523% |
| 1994 | 52 | -31.839% |
| 1995 | 43 | +72.001% |
| 1996 | 81 | +107.484% |
| 1997 | 23 | +84.096% |
| 1998 | 11 | -6.742% |
| 1999 | 17 | -19.274% |
| 2000 | 19 | +50.437% |
| 2001 | 7 | +12.257% |
| 2002 | 13 | -18.983% |
| 2003 | 3 | -22.169% |
| 2004 | 17 | -32.315% |
| 2005 | 42 | +8.757% |
| 2006 | 58 | +19.377% |
| 2007 | 121 | +175.575% |
| 2008 | 156 | +82.771% |
| 2009 | 124 | +94.039% |
| 2010 | 118 | -8.746% |
| 2011 | 96 | +29.618% |
| 2012 | 110 | +72.281% |
| 2013 | 153 | +27.782% |
| 2014 | 152 | +33.690% |
| 2015 | 209 | +134.316% |
| 2016 | 194 | -29.141% |
| 2017 | 203 | -39.426% |
| 2018 | 221 | -137.625% |
| 2019 | 232 | -94.451% |
| 2020 | 235 | -171.640% |
| 2021 | 238 | -78.336% |
| 2022 | 241 | -148.312% |
| 2023 | 230 | -130.971% |
| 2024 | 239 | -206.850% |
| 2025 | 240 | -119.803% |
| 2026 | 217 | -70.530% |

## 五门（跑前冻结）

- G1_net_at_x1 = **FAIL**
- G2_net_at_x3 = **FAIL**
- G3_beats_control_x3 = **PASS**
- G4_year_share = **FAIL**
- G5_drop_best_year = **FAIL**

- 正收益年占比 50%（合格年 26 个，门槛 60%）
- G5: best year 2007 removed (+175.575%)
- 判词: **REJECT**（未过: G1_net_at_x1, G2_net_at_x3, G4_year_share, G5_drop_best_year）

## 彩票分解（事后，不可选择）

- 开→次日开: 出场日再涨停 6.88% 的事件，旗开得胜贡献了均值的大头；剔掉它们后均值 -0.95%（x1）
- 开→次日收: 出场日再涨停 6.88% 的事件，旗开得胜贡献了均值的大头；剔掉它们后均值 -1.13%（x1）

## 已知局限

- Panel is today's listed universe: delisted names are absent, so the event count is a floor and the tail is cleaner than it was.
- ST names' 5% band is invisible here; they are missing from the event set rather than mis-tagged.
- The control is a same-session random draw, not a same-industry draw; a sector-wide gap-down day can still make the bucket look like skill.
- next_open charges two sides for a one-session hold, which is conservative rather than exact (no stamp duty on ETFs, 5bp on the sell side for shares only).
- The exit-at-limit split is hindsight: it measures how much of the mean is a lottery nobody can select at the open.

```
control_rule: same sessions as the events, gap in the census bucket 0 (-inf,-2), did not limit up at t, next day not one-word; SEED 20261201
```
