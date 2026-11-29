# 8% 的承诺，能不能只用「已经见过的数据」保住？

cell `etf_book_vol_causal` | evidence_cutoff 2026-11-27 | 判决 **THE_RULE_CAN_KEEP_ITS_OWN_PROMISE_CAUSALLY**

这本书承诺 8% 波动、交付 10.51%。只用「已经走完的持仓」学到倍率后，rms 臂交付 8.08%（差 0.08pp），median 臂交付 10.10%（差 2.10pp）——causal_rms 四条腿全过，年化代价 -2.60pp（对 standing_8），所以标签可以改成真话。

**边界**：这里的「采纳」只关于标签能不能变成真话。生产卡的定仓规则仍是 `standing_8`，换规则是另一件有各自代价与批准面的决定——本面只回答「不靠拟合、只靠已经见过的数据，这个承诺能不能保住、代价多少」。

尺子与父面 `results/etf_book_vol_promise.json` 同源：同一本书（5 名、20 日网格、10bp/边、目标 8%），同一 60 日协方差估计；唯一变化是分母里的倍率 m。

## 四条臂

| 臂 | 说明 | 年化 | 波动 | 夏普 | 最大回撤 | 交付/承诺 |
|---|---|---|---|---|---|---|
| reference_no_target | vol_target=None, the un-de-levered book | 14.90% | 16.36% | 0.966 | -16.04% | 2.04x |
| standing_8 | vol_target=8%, 60-bar covariance (published) | 10.94% | 10.51% | 1.080 | -10.56% | 1.31x |
| causal_median | vol_target=8%, m = median(realised/estimated) over COMPLETED holds | 10.98% | 10.10% | 1.124 | -10.44% | 1.26x |
| causal_rms | vol_target=8%, m = rms(realised/estimated) over COMPLETED holds | 8.34% | 8.08% | 1.072 | -8.80% | 1.01x |
| in_sample_const | vol_target=8 pct, m = 1.313750 (the parent's own in-sample ratio; pin, not a rule) | 8.67% | 8.21% | 1.096 | -8.12% | 1.03x |

## 因果倍率学到了什么

| 臂 | 决策数 | 最终 m | 中位 m | 活跃占比 | 前半 m | 后半 m | 漂移 | 隐含目标 |
|---|---|---|---|---|---|---|---|---|
| causal_median | 84 | 1.030 | 1.014 | 92.9% | 1.137 | 1.013 | 10.9% | 7.89% |
| causal_rms | 84 | 1.354 | 1.374 | 92.9% | 1.469 | 1.361 | 7.4% | 5.82% |

## 对 standing_8 的代价（配对块 bootstrap，20 日块 × 1000 抽）

| 臂 | 年化差 | 区间 | 波动差 | 夏普差 | 回撤差 |
|---|---|---|---|---|---|
| causal_median | +0.04pp | [-0.54, +0.62] | -0.41pp | +0.044 | +0.12pp |
| causal_rms | -2.60pp | [-4.92, -0.50] | -2.43pp | -0.008 | +1.76pp |
| in_sample_const | -2.27pp | [-4.13, -0.44] | -2.30pp | +0.016 | +2.44pp |

## 采纳规则（跑之前冻结）

- 全窗交付波动落在 8% ±1pp，且样本外落在 ±2pp；
- 全窗夏普不比 standing_8 差超过 0.02；
- 倍率真正生效的决策占比 ≥ 50%；
- m 前后半漂移 ≤ 50%；
- 偏好顺序固定：causal_rms → causal_median。

逐臂逐腿：

| 臂 | 全窗带内 | 样本外带内 | 夏普不更差 | 活跃够 | 不漂移 | 结论 |
|---|---|---|---|---|---|---|
| causal_rms | PASS | PASS | PASS | PASS | PASS | ADOPT |
| causal_median | FAIL | FAIL | PASS | PASS | PASS | 不采纳 |

## 校验

- C1_standing_arm_reproduces_the_parent: PASS
- C2_const_ratio_pin_reproduces_the_parent_calibrated_arm: PASS
- C3_no_arm_levers_up: PASS
- C4_multiplier_is_finite_and_sane: PASS
- C5_causal_arms_shrink_the_book: PASS
- C6_verdict_follows_from_the_legs: PASS

## 没有回答的问题

- the multiplier is learned from completed holds only; it cannot see the hold it is sizing, so it lags a regime break by one settlement interval
- m is estimated on the equal-weight book the engine actually holds; a weight scheme that changes mid-hold would need its own settlement logic
- the causal arms can only de-lever (cap 1.0); a rule allowed to lever up is a different, unpriced risk
- delivered vol is measured on open-to-open equity; intraday vol is not in this face
- the parent's in-sample arm is reproduced only as a pin -- it remains a counterfactual, never a target to run blind
