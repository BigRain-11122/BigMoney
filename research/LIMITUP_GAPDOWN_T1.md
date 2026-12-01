# 涨停次日低开 >2%（T+1 约束下）· bm-c r2353

> 本页由 `scripts/limitup_gapdown_t1_rule.py --write` 渲染，读数全部来自
> `results/limitup_gapdown_t1_rule.json`。手改一位即 `--check` rc3。

- 面: `limitup_gapdown_t1_rule` · cutoff `2026-11-30` · 面板 8775 bars × 5221 symbols (19901219 → 20261130)
- 事件: close-at-limit at t, fillable open at t+1 (no one-word next day), gap open[t+1]/close[t]-1 < -2.0%
- 事件数 20413 · 对照数 20413 · 成本 13.041 bp/边 (26.082 bp 往返) · 臂 x1 / x3

## 结论

The census bucket is real but not spendable as published: same-session round trip nets +0.90% (illegal under T+1). Held overnight to the next open it nets -0.53% at cost x1 and -1.05% at cost x3; held one full session it nets -0.03%. An ordinary name that gapped the same nets -1.56% on the same overnight leg, so the limit-up label is worth +1.03pp. Daily-basket t=-0.72 (the per-event t was inflated by clustering). Verdict REJECT on G1_net_at_x1, G2_net_at_x3, G4_year_share, G5_drop_best_year.

## 三条腿（每个事件，扣两遍边成本）

| 腿 | 可执行性 | n | 净 x1 | 净 x3 | 中位 | 胜率 |
|---|---|---|---|---|---|---|
| 当日开→当日收 | NOT_EXECUTABLE | 20413 | +0.90% | +0.38% | -0.01% | 49.97% |
| 开→次日开 | EXECUTABLE | 20330 | -0.53% | -1.05% | -0.93% | 42.55% |
| 开→次日收 | EXECUTABLE | 20330 | -0.03% | -0.55% | -0.62% | 46.32% |

## 对照臂（同样缺口、当天没涨停的普通票）

| 腿 | n | 净 x1 | 净 x3 | 中位 |
|---|---|---|---|---|
| 当日开→当日收 | 20413 | -1.37% | -1.90% | -1.26% |
| 开→次日开 | 20355 | -1.56% | -2.08% | -1.43% |
| 开→次日收 | 20355 | -1.13% | -1.66% | -1.27% |

## 日篮子（每个交易日一篮子等权，t 才可信）

口径：有事件的交易日把全部资金投进当日篮子（等权、无杠杆），无事件日持现金；年化=日均×250，Sharpe 按全会话轴。**每个交易日等权**意味着 1990 年代只有几只票的日子与今天几百只的日子同权，所以年化一行对早期薄日子敏感——判词只用逐事件净额与逐年占比。

| 组合 | 年化 x1 | 年化 x3 | Sharpe x1 | 日 t (x1) | 最大回撤 x1 | 事件日 |
|---|---|---|---|---|---|---|
| 事件 · 开→次日开 | -6.58% | -68.08% | -0.121 | -0.72 | -100.00% | 4138 |
| 事件 · 开→次日收 | +49.84% | -11.66% | 0.758 | 4.49 | -97.53% | 4138 |
| 对照 · 开→次日开 | -20.30% | -50.19% | -0.623 | -3.69 | -99.99% | 2011 |
| 事件 · 当日开→当日收 | +157.66% | +95.96% | 3.299 | 19.54 | -53.33% | 4151 |

## 分代（以 20160101 为界·市场结构边界·非调参）

| 代 | 事件日 | 开→次日开 净 x1 | x3 | 年化 x1 | Sharpe | 日 t | 正收益年 | 开→次日收 x1 |
|---|---|---|---|---|---|---|---|---|
| pre_2016 | 5393 | +0.07% | -0.46% | +28.67% | 0.732 | 4.33 | 17/23 | +0.65% |
| post_2016 | 15020 | -0.74% | -1.26% | -35.25% | -0.94 | -5.57 | 0/11 | -0.27% |

## 逐年（事件 · 开→次日开 · x1）

| 年 | 事件日 | 年度合计 |
|---|---|---|
| 1991 | 3 | +15.884% |
| 1992 | 12 | +108.574% |
| 1993 | 10 | +31.523% |
| 1994 | 52 | -31.931% |
| 1995 | 43 | +72.001% |
| 1996 | 82 | +102.306% |
| 1997 | 23 | +84.096% |
| 1998 | 11 | -6.742% |
| 1999 | 17 | -19.274% |
| 2000 | 19 | +50.437% |
| 2001 | 7 | +12.257% |
| 2002 | 13 | -18.798% |
| 2003 | 3 | -22.169% |
| 2004 | 17 | -32.315% |
| 2005 | 42 | +8.757% |
| 2006 | 59 | +14.480% |
| 2007 | 121 | +175.617% |
| 2008 | 156 | +78.446% |
| 2009 | 124 | +94.039% |
| 2010 | 117 | -8.596% |
| 2011 | 96 | +29.611% |
| 2012 | 110 | +72.281% |
| 2013 | 153 | +27.784% |
| 2014 | 152 | +33.607% |
| 2015 | 209 | +134.392% |
| 2016 | 194 | -29.141% |
| 2017 | 203 | -39.402% |
| 2018 | 221 | -137.631% |
| 2019 | 232 | -94.530% |
| 2020 | 235 | -171.641% |
| 2021 | 238 | -77.850% |
| 2022 | 241 | -148.311% |
| 2023 | 230 | -130.993% |
| 2024 | 239 | -206.861% |
| 2025 | 240 | -119.660% |
| 2026 | 214 | -81.347% |

## 五门（跑前冻结）

- G1_net_at_x1 = **FAIL**
- G2_net_at_x3 = **FAIL**
- G3_beats_control_x3 = **PASS**
- G4_year_share = **FAIL**
- G5_drop_best_year = **FAIL**

- 正收益年占比 50%（合格年 26 个，门槛 60%）
- G5: best year 2007 removed (+175.617%)
- 判词: **REJECT**（未过: G1_net_at_x1, G2_net_at_x3, G4_year_share, G5_drop_best_year）

## 彩票分解（事后，不可选择）

- 开→次日开: 出场日再涨停 6.89% 的事件，旗开得胜贡献了均值的大头；剔掉它们后均值 -0.95%（x1）
- 开→次日收: 出场日再涨停 6.89% 的事件，旗开得胜贡献了均值的大头；剔掉它们后均值 -1.14%（x1）

## 已知局限

- Panel is today's listed universe: delisted names are absent, so the event count is a floor and the tail is cleaner than it was.
- ST names' 5% band is invisible here; they are missing from the event set rather than mis-tagged.
- The control is a same-session random draw, not a same-industry draw; a sector-wide gap-down day can still make the bucket look like skill.
- next_open charges two sides for a one-session hold, which is conservative rather than exact (no stamp duty on ETFs, 5bp on the sell side for shares only).
- The exit-at-limit split is hindsight: it measures how much of the mean is a lottery nobody can select at the open.

```
control_rule: same sessions as the events, gap in the census bucket 0 (-inf,-2), did not limit up at t, next day not one-word; SEED 20261201
```
