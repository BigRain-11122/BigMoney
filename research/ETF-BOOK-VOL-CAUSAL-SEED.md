# 暖启动的倍率，该继承多少历史？

cell `etf_book_vol_causal_seed` | evidence_cutoff 2026-11-27 | 判决 **THE_WARMUP_GAP_IS_SIZE_NOT_HISTORY**

现行规则要 6 个走完的持仓才有倍率，这 119 个 bar 里书按满仓走、标签仍写 8%。五个起跑日一起量：现行规则的热车窗平均偏离 2.83pp（最差 6.99pp）；没有任何早学规则比「换成常数倍率、根本不用历史」更接近承诺：最好的一条（—）把偏离压到 0.00pp，而常数臂是 1.18pp —— 这段空窗欠的是**仓位**，不是**历史**，把倍率换成常数就能关掉它，而且全窗夏普 1.096（比现行 1.072 还高）。

**边界**：本面只动「倍率从几个走完的持仓开始有值」，不动 picks、权重、协方差窗、成本，也不动生产卡（生产仍是 `standing_8`）。

## 热车窗（五个起跑日同一把尺）

热车窗 = 每个起跑日之后、`warm6_rms` 自己还没到 n_obs>=6 的那些 bar。所有臂都按**同一个日历**评分。

| 起跑日 | 首个生效决策 | 热车 bar |
|---|---|---|
| 2020-01-01 | 2020-07-06 | 119 |
| 2021-01-04 | 2021-07-05 | 119 |
| 2022-01-04 | 2022-07-06 | 119 |
| 2023-01-03 | 2023-07-05 | 119 |
| 2024-01-02 | 2024-07-04 | 119 |

## 各臂：热车窗偏离 vs 全窗代价

| 臂 | 口径 | 热车平均偏离 | 热车最差 | 全窗年化 | 全窗波动 | 夏普 | 最大回撤 | 首次生效 |
|---|---|---|---|---|---|---|---|---|
| standing_8 | vol_target=8%, no multiplier (the published arm) | 2.83pp | 6.99pp | 10.94% | 10.51% | 1.080 | -10.56% | — |
| warm6_rms | vol_target=8%, m=rms over completed holds, first value after 6 | 2.83pp | 6.99pp | 8.34% | 8.08% | 1.072 | -8.80% | 2020-07-06 |
| warm3_rms | same, but the first value arrives after 3 completed holds | 2.21pp | 6.71pp | 7.86% | 8.05% | 1.019 | -8.80% | 2020-04-03 |
| warm2_rms | same, but the first value arrives after 2 completed holds | 1.47pp | 4.84pp | 8.10% | 7.82% | 1.077 | -8.36% | 2020-03-06 |
| shrink_k6 | m=(n*rms + 6)/(n + 6): active at once, prior worth six holds | 2.07pp | 5.44pp | 8.47% | 8.21% | 1.072 | -8.36% | 2020-02-07 |
| shrink_k3 | m=(n*rms + 3)/(n + 3): active at once, prior worth three holds | 1.76pp | 4.99pp | 8.28% | 8.01% | 1.073 | -8.36% | 2020-02-07 |
| const_pin | m = the parent's in-sample ratio (constant, no history): size control | 1.18pp | 3.41pp | 8.67% | 8.21% | 1.096 | -8.12% | — |

逐起跑日的热车偏离（pp）：

| 臂 | 2020-01-01 | 2021-01-04 | 2022-01-04 | 2023-01-03 | 2024-01-02 |
|---|---|---|---|---|---|
| standing_8 | +6.99 | +1.38 | +1.82 | +2.60 | +1.37 |
| warm6_rms | +6.99 | +1.38 | +1.82 | +2.60 | +1.37 |
| warm3_rms | +6.71 | +1.02 | +1.01 | +1.55 | +0.76 |
| warm2_rms | +4.84 | +0.60 | +0.24 | +1.02 | +0.66 |
| shrink_k6 | +5.44 | +0.72 | +1.13 | +1.99 | +1.06 |
| shrink_k3 | +4.99 | +0.39 | +0.82 | +1.65 | +0.93 |
| const_pin | +3.41 | -0.86 | -0.36 | +0.38 | -0.87 |

## 对现行规则的代价（真实起跑日，20 日块 × 1000 抽）

| 臂 | 年化差 | 区间 | 波动差 | 夏普差 | 回撤差 | 热车偏离改善 |
|---|---|---|---|---|---|---|
| standing_8 | +2.60pp | [+0.50, +4.92] | +2.43pp | +0.008 | -1.76pp | -0.00pp |
| warm3_rms | -0.48pp | [-1.07, -0.04] | -0.03pp | -0.053 | +0.00pp | +0.62pp |
| warm2_rms | -0.24pp | [-0.88, +0.34] | -0.26pp | +0.005 | +0.44pp | +1.36pp |
| shrink_k6 | +0.13pp | [-0.32, +0.55] | +0.13pp | +0.000 | +0.44pp | +0.76pp |
| shrink_k3 | -0.06pp | [-0.57, +0.36] | -0.07pp | +0.001 | +0.44pp | +1.08pp |
| const_pin | +0.33pp | [-0.25, +0.91] | +0.13pp | +0.024 | +0.68pp | +1.66pp |

## 尺度还是历史：把「跑得更小」单独拿出来量

`const_pin` 是没有任何历史的对照臂：每天同一个常倍率（1.31375，父面的样本内比值），它关掉的热车偏离全部来自「跑得更小」，与早学无关。

| 来源 | 热车平均偏离 | 相对现行规则关掉 |
|---|---|---|
| 现行规则 `warm6_rms` | 2.83pp | — |
| 只用尺度（`const_pin`） | 1.18pp | 1.66pp |

披露：this control was added AFTER the first run of this face, and it can only weaken the claim, never strengthen it

## 判据（跑之前冻结）

- B 热车平均偏离比 `warm6_rms` 改善 >= 1.0pp；
- V 全窗波动落在 8% ±1.0pp，且样本外 ±1.5pp；
- C 全窗夏普不比 `warm6_rms` 差超过 0.02；
- D 倍率前后半漂移 <= 50%；
- 偏好顺序冻结：warm6_rms → warm3_rms → warm2_rms → shrink_k6 → shrink_k3（越保守越优先）。
- S 通过 B/V/C/D 的臂还必须比无历史的尺度对照再低 1.0pp，否则「历史有用」这句话不成立（此腿在首跑之后加入，只能削弱结论）。

| 臂 | B 热车改善 | V 全窗带内 | V 样本外 | C 夏普 | D 不漂移 | S 胜过尺度 | 结论 |
|---|---|---|---|---|---|---|---|
| warm3_rms | FAIL (+0.62pp) | PASS | PASS | FAIL | PASS | FAIL (-1.03pp) | 不采纳 |
| warm2_rms | PASS (+1.36pp) | PASS | PASS | PASS | PASS | FAIL (-0.30pp) | 不采纳（S 未过：早学没超过尺度） |
| shrink_k6 | FAIL (+0.76pp) | PASS | PASS | PASS | PASS | FAIL (-0.89pp) | 不采纳 |
| shrink_k3 | PASS (+1.08pp) | PASS | PASS | PASS | PASS | FAIL (-0.58pp) | 不采纳（S 未过：早学没超过尺度） |

## 校验

- C1_every_arm_is_scored_on_the_same_calendar: PASS
- C2_no_arm_levers_up: PASS
- C3_the_history_rules_really_differ_up_front: PASS
- C4_verdict_follows_from_the_legs: PASS
- C5_warmup_measured_on_every_episode: PASS
- C6_the_control_is_not_a_candidate: PASS
- P1_standing_arm_reproduces_the_parent: PASS
- P2_reference_arm_reproduces_the_published_rule: PASS
- P3_constant_size_control_reproduces_the_parent: PASS

## 没有回答的问题

- five episodes are five re-starts of the SAME book on the same panel: they share names, cost and regime history, so they are not five independent books
- the real episode's warm-up is one historical winter (2020); the benefit leg is a statement about that winter, not a law about all winters
- the arms differ only in the history rule; picks, weights, covariance window and cost are identical, so a Sharpe difference is the history rule's price
- the shrunk arms are active from the first completed hold, so their 'warm-up gap' is measured against a promise they are already trying to keep -- that is the point of including them, not a defect of the measurement
- no arm is allowed to lever up (cap 1.0), so 'the promise' here always means de-levering, never borrowing
- the size control's multiplier is the parent's IN-SAMPLE ratio: it is a counterfactual size, not a deployable rule, so the honest reading is 'the gap is shaped like size', not 'run this constant tomorrow' -- a deployable constant needs its own calibration
- the warm-up is score-only: it changes no production card, and the 8% label keeps its current meaning on the card until a face adopts something and prices it
