# 因果 8% 承诺，扛不扛得住换相位、换成本、切时段？

cell `etf_book_vol_causal_stress` | evidence_cutoff 2026-11-27 | 判决 **THE_CAUSAL_PROMISE_SURVIVES_ONLY_SOME_DECLARED_PERTURBATIONS**

因果倍率在基准格交付 8.08%（承诺 8%、差 +0.08pp），代价 -2.60pp/年、夏普与 standing_8 持平。4 格中只有 3 格过关；最弱的是「phase」轴（phase_10 格，余量 -0.025），那里承诺与夏普的持平同时变薄——这条判词只在被点名的格上成立。

**它问的问题只有一个**（跑前冻结）：`causal_rms` 在相位 / 成本 / 样本窗被改动后，还保不保得住 8% 的波动带、还保不保得出与 `standing_8` 持平的夏普。它不问哪一格最好（那是选窗不是稳健性），也不重新决定生产卡要不要换规则（那是 r2298 的事）。

尺子与父面 `results/etf_book_vol_causal.json` 同源：同一本书（5 名、20 日网格、10bp/边、目标 8%）、同一 60 日协方差、同一 `rms` 因果倍率。基准格必须逐位复现父面两条臂（容差 1e-09），否则本页不发判词。

## 各扰动格（两条臂同格重算）

| 格 | 轴 | 成本 | 相位 | 起点 | standing 波动 | standing 夏普 | rms 波动 | rms 夏普 | 承诺差 | 代价/年 | 波动余量 | 夏普余量 | 结论 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | reference | x1.0 | +0 | 2020-01-02 | 10.51% | 1.080 | 8.08% | 1.072 | +0.08pp | -2.60pp | +0.920 | +0.012 | PASS |
| cost_x2 | cost | x2.0 | +0 | 2020-01-02 | 10.52% | 0.950 | 8.09% | 0.945 | +0.09pp | -2.21pp | +0.910 | +0.015 | PASS |
| cost_x3 | cost | x3.0 | +0 | 2020-01-02 | 10.55% | 0.819 | 8.11% | 0.818 | +0.11pp | -1.82pp | +0.890 | +0.019 | PASS |
| phase_5 | phase | x1.0 | +5 | 2020-01-09 | 11.00% | 0.871 | 8.36% | 0.900 | +0.36pp | -1.87pp | +0.640 | +0.049 | PASS |
| phase_10 | phase | x1.0 | +10 | 2020-01-16 | 11.17% | 0.661 | 8.55% | 0.616 | +0.55pp | -1.89pp | +0.450 | -0.025 | FAIL |

## 按轴取最弱格（判词挂在哪一根轴上）

| 轴 | 最弱格 | 余量 | 承诺差 | 代价/年 | 该格结论 |
|---|---|---|---|---|---|
| cost | cost_x2 | +0.015 | +0.09pp | -2.21pp | PASS |
| phase | phase_10 | -0.025 | +0.55pp | -1.89pp | FAIL |

## 切时段（同一个基准路径的读数，不计入判词）

| 段 | 区间 | standing 波动 | rms 波动 | 承诺差 | 代价/年 | 结论 |
|---|---|---|---|---|---|---|
| split_is | 起..2023-12-31 | 10.31% | 8.05% | +0.05pp | -1.70pp | FAIL |
| split_oos | 2023-12-31..末 | 10.79% | 8.13% | +0.13pp | -3.98pp | PASS |
| split_first_half | 起..2023-06-16 | 10.55% | 8.13% | +0.13pp | -2.17pp | FAIL |
| split_second_half | 2023-06-16..末 | 10.48% | 8.04% | +0.04pp | -3.07pp | PASS |

## 判据（跑前冻结）

- G1 |rms_vol-8%| <= vol_tol_pp
- G2 rms_sharpe >= standing_sharpe - sharpe_tol
- 容差：波动 ±1.0pp、夏普 0.02、尺子自证 1e-09
- 判词 = 计数：全过 / 部分过 / 全不过 三态，不分先后、不挑最好格

## 校验

- C0_baseline_reproduces_the_parent_standing: PASS
- C0b_baseline_reproduces_the_parent_causal_rms: PASS
- C1_same_cutoff_as_parent: PASS
- C2_rms_never_exceeds_standing_vol: PASS
- C3_legs_rederive_from_stored_numbers: PASS
- C4_verdict_follows_from_the_count: PASS
- C5_multiplier_finite_and_sane: PASS
- C6_phase_cells_start_later: PASS
- C7_higher_cost_lowers_standing_cagr: PASS

## 没有回答的问题

- phase shifts move the decision grid but not the estimator: the multiplier is still learned from a from-scratch pending set in each cell, so a phase cell starts with m=1.0 and warms up on its own
- the sample splits read the same baseline path; they describe where in time the promise holds, they are not independent perturbations and are not scored
- cost is a per-side haircut applied to the same turnover; a real cost that scales with the de-levered book (scale-dependent impact) is a different model
- the causal arms may only de-lever (cap 1.0); the promise is not tested against a rule allowed to lever up
- delivered vol is open-to-open; intraday vol and gap risk are outside this face
- this face does not re-price the production card and does not adopt anything: the label decision stays with r2298
