# 学到的仓位，能不能带到下一次起跑？

cell `etf_book_vol_causal_pin` | evidence_cutoff 2026-11-27 | 判决 **THE_COLD_START_MUST_BE_RE_MEASURED_AT_EACH_LAUNCH**

热车窗里的偏离是仓位问题，可 r2303 用的那个常数是**事后**才知道的；起跑当天手上真有的，只有上一段书自己学到的倍率。四个「有上一段可继承」的起跑日一起量：现行规则偏离 1.79pp，事后常数 0.62pp；最好的继承（pin_last）把偏离从 1.79pp 压到 1.19pp，省下 0.60pp——是事后常数所买（1.17pp）的 51%；但它是往反方向过头（四个起跑窗平均波动 7.48%，比 8% 还低），而且在冻结的 1.0pp 门槛之下：旧倍率真的有用，却不足以删掉冷启动，只能打个折。

**边界**：本面只改「起跑时用什么倍率」，不动 picks、权重、协方差窗、成本，也不动生产卡（生产仍是 `standing_8`）。每一臂的倍率都只用起跑日**之前**书上已有的数值，所以臂内无事后信息；唯一带事后信息的是 `const_insample`，它是天花板，不是候选。

## 热车窗逐起跑日（同一把尺：参考臂自己定窗）

热车窗 = 每个起跑日之后、`warm6_rms` 自己还没到 n_obs>=6 的那些 bar。

| 起跑日 | 窗 bar | 起跑前可见倍率行 | 带过来的 m | standing_8 | warm6_rms | const_insample | pin_last | pin_6 | pin_mean |
|---|---|---|---|---|---|---|---|---|---|
| 2020-01-01 | 119 | 0 | 1.0000 | +6.99 | +6.99 | +3.41 | +6.99 | +6.99 | +6.99 |
| 2021-01-04 | 119 | 13 | 1.6566 | +1.38 | +1.38 | -0.86 | -2.34 | -2.80 | -1.49 |
| 2022-01-04 | 119 | 25 | 1.4837 | +1.82 | +1.82 | -0.36 | -1.23 | -1.36 | -1.30 |
| 2023-01-03 | 119 | 37 | 1.3931 | +2.60 | +2.60 | +0.38 | -0.10 | -0.24 | -0.58 |
| 2024-01-02 | 119 | 49 | 1.3563 | +1.37 | +1.37 | -0.87 | -1.09 | -1.12 | -1.55 |

表格单位 pp（热车窗实现波动 − 8%）；正数为跑热。

**第一个起跑日没有「上一段」**：可见行 0，所有候选的 m 都是 1.0，于是它与 `standing_8` 逐位相同——这不是巧合，是继承法在冷启动时的定义。

## 腿（四个有继承的起跑日 = 主张；五个一起 = 透明）

| 臂 | 四起跑 |绝对偏离| | 五起跑 |绝对偏离| | 对现行改善(四) | 距事后常数 | 再起跑窗波动均值 | 再起跑窗夏普均值 | 过腿 |
|---|---|---|---|---|---|---|---|
| standing_8 | 1.79 | 2.83 | +0.00 | +1.17 | 10.70 | 1.011 | 不过 |
| warm6_rms | 1.79 | 2.83 | — | — | 8.57 | 1.014 | —（参考臂） |
| const_insample | 0.62 | 1.18 | +1.17 | +0.00 | 8.28 | 1.001 | —（天花板） |
| pin_last | 1.19 | 2.35 | +0.60 | +0.57 | 7.48 | 1.002 | 不过 |
| pin_6 | 1.38 | 2.50 | +0.41 | +0.76 | 7.28 | 1.001 | 不过 |
| pin_mean | 1.23 | 2.38 | +0.56 | +0.61 | 7.43 | 0.999 | 不过 |

`share_of_the_ceiling_closed` = 对现行改善 ÷ 事后常数所买的那个差：它说的是「旧倍率买到了事后答案的几成」，只印不设门。

| 臂 | 占事后常数 |
|---|---|
| pin_last | 51% |
| pin_6 | 35% |
| pin_mean | 48% |

## 四个再起跑窗口（V/C 在这里量：每个起跑日自己的整段）

| 臂 | 2021-01-04 波动/夏普 | 2022-01-04 波动/夏普 | 2023-01-03 波动/夏普 | 2024-01-02 波动/夏普 |
|---|---|---|---|---|
| standing_8 | 9.79 / 1.20 | 9.93 / 1.20 | 11.63 / 0.76 | 11.43 / 0.89 |
| warm6_rms | 8.28 / 1.21 | 8.28 / 1.14 | 8.80 / 0.75 | 8.93 / 0.96 |
| const_insample | 7.61 / 1.19 | 7.75 / 1.21 | 9.06 / 0.73 | 8.71 / 0.89 |
| pin_last | 6.03 / 1.19 | 6.89 / 1.21 | 8.57 / 0.72 | 8.44 / 0.89 |
| pin_6 | 5.54 / 1.19 | 6.77 / 1.21 | 8.42 / 0.72 | 8.40 / 0.89 |
| pin_mean | 6.94 / 1.19 | 6.83 / 1.21 | 8.07 / 0.71 | 7.87 / 0.89 |

**为什么 V/C 量在这里而不是基准起跑窗**：第一个起跑日对所有候选都没有上一段（腿 P4 钉死它等于 `standing_8`），拿基准窗当尺子等于用 `standing_8` 自己的数字判候选——那是尺子的缺陷，不是继承的读数。这条修正在首跑之后加、已披露，且只在更严的方向上改（基准窗读数仍逐行印在下面）。

## 基准起跑窗读数（2020 起跑、与父面同口径；候选在此等于 `standing_8`，见 P4）

| 臂 | 年化 | 波动 | 夏普 | 最大回撤 | 平均仓位 | 换手/决策 |
|---|---|---|---|---|---|---|
| standing_8 | 10.94% | 10.51% | 1.080 | -10.56% | 0.698 | 1.082 |
| warm6_rms | 8.34% | 8.08% | 1.072 | -8.80% | 0.518 | 0.010 |
| const_insample | 8.67% | 8.21% | 1.096 | -8.12% | 0.550 | 0.010 |
| pin_last | 10.94% | 10.51% | 1.080 | -10.56% | 0.698 | 0.013 |
| pin_6 | 10.94% | 10.51% | 1.080 | -10.56% | 0.698 | 0.013 |
| pin_mean | 10.94% | 10.51% | 1.080 | -10.56% | 0.698 | 0.013 |

## 判词怎么来的

腿 O/B/V/C/K 的阈值在脚本头注里冻结（先于运行写下）：O 是主张（四个有继承的起跑日上，`|偏离|` 比现行规则低 ≥1.0pp），K 是良心底线（离事后常数不超过 1.0pp），V/C 保证不是靠把书跑小或跑亏换来的。偏好顺序冻结为 pin_last → pin_6 → pin_mean（用的旧证据越少越优先）。

## 诚实边界

- five episodes are five re-starts of the SAME book on the same panel: they share names, cost and regime history, so they are not five independent books
- the four 'launches with a prior' all inherit from the same base-episode history, so the benefit is one book's memory reused four times, not four independent memories
- the real 2020 launch has no prior at all and every candidate is exactly standing_8 there: the carry-forward idea cannot help the first launch by construction
- the ceiling arm's multiplier is measured in-sample over the whole window; it is what the size would have been with the future known, and it is never a candidate
- no arm is allowed to lever up (cap 1.0), so 'the promise' here always means de-levering
- the warm-up is score-only: it changes no production card, and the 8% label keeps its current meaning until a face adopts a sizing rule and prices it

## 复跑

```
python scripts/etf_book_vol_causal_pin.py run      # 重算本页与 JSON
python scripts/etf_book_vol_causal_pin.py --check  # 页与面逐字节 + 腿重算
python scripts/etf_book_vol_causal_pin.py --selftest
```
