# 面输入指纹普查：谁能说出「我的输入被重写过」

> 生成：2026-12-27T16:15:27 · 工具 `scripts/face_input_pin_census.py` · 面 `results/face_input_pin_census.json`

只问三件事，全部按**已发布载荷的值形态**判定，不猜关键词：面里有没有输入指纹（dict[str,hex]）、只记了分支日期、还是什么都没有。再把面连回字面提到它文件名的写者，看那个写者有没有 `def check(` 与 `STALE` 这个词面——链的修复契约就是这个词（r1850）。

## 读数

| 形态 | 面数 | 它能不能回答 |
|---|---|---|
| PINNED（带输入指纹） | 31 | 「同一根 bar 上我的输入被重写过吗」——能 |
| BAR_ONLY（只记分支日期） | 1034 | 只能答「我比输入旧吗」，答不出上面那句 |
| UNANCHORED / UNREADABLE | 4989 | 自检只重算自己 = 没有「我过期了」这个状态（r1935） |

**待补指纹工单（BAR_ONLY × 有写者 × 不会自愈）= 367 张**

| 面 | 写者数 | 写者 | 记的日期键 |
|---|---|---|---|
| `a158_tsgate_p1.json` | 5 | scripts/a158_gate_recheck.py, scripts/a158_gate_timing_prescreen.py | evidence_cutoff |
| `aggr_fullpool_battery.json` | 2 | scripts/aggr_capacity_probe.py, scripts/aggr_fullpool_battery.py | evidence_cutoff |
| `astock_resid_veto_layer.json` | 2 | scripts/astock_resid_veto_layer.py, scripts/resid_veto_pool_audit.py | evidence_cutoff |
| `cash_shelf_wait_payback.json` | 2 | scripts/cash_shelf_wait_payback.py, scripts/cash_shelf_year_by_year.py | evidence_cutoff |
| `cb_dual_low_seasoning.json` | 2 | scripts/cb_dual_low_age_band.py, scripts/cb_dual_low_seasoning.py | evidence_cutoff |
| `cb_dual_low_young_sleeve_ladder.json` | 3 | scripts/cb_dual_low_young_sleeve_ladder.py, scripts/cb_dual_low_young_sleeve_risk.py | evidence_cutoff |
| `cb_gate_floor_funding.json` | 3 | scripts/cb_gate_floor_funding.py, scripts/cb_gate_floor_occupancy.py | evidence_cutoff |
| `cb_gate_floor_occupancy.json` | 2 | scripts/cb_gate_floor_occupancy.py, scripts/cb_gate_floor_witness.py | evidence_cutoff |
| `corr_watch.json` | 2 | scripts/ce_admission_intake.py, scripts/corr_watch.py | evidence_cutoff |
| `current_market_stable_profit.json` | 2 | scripts/spm_j4_attribution.py, scripts/t28_stable_profit.py | evidence_cutoff |
| `decision_chain_e2e.json` | 3 | scripts/decision_chain_e2e.py, scripts/decision_chain_v2.py | evidence_cutoff |
| `decision_chain_v2.json` | 2 | scripts/decision_chain_v2.py, scripts/decision_chain_v3_tournament.py | evidence_cutoff |
| `etf_book_arms_signflip.json` | 2 | scripts/etf_book_arms_signflip.py, scripts/etf_book_production.py | evidence_cutoff |
| `etf_book_buffer_adoption.json` | 2 | scripts/etf_book_buffer_adoption.py, scripts/etf_book_hysteresis.py | evidence_cutoff |
| `etf_book_cap_beta_units.json` | 3 | scripts/etf_book_cap_beta_power.py, scripts/etf_book_cap_beta_units.py | evidence_cutoff |
| `etf_book_entry_gate.json` | 2 | scripts/etf_book_entry_gate.py, scripts/etf_book_seat_alarm_reach.py | evidence_cutoff |
| `etf_book_exit_liquidity.json` | 2 | scripts/etf_book_exit_liquidity.py, scripts/etf_book_forced_hold.py | evidence_cutoff |
| `etf_book_flip_contamination.json` | 2 | scripts/etf_book_flip_contamination.py, scripts/etf_book_shock_day.py | evidence_cutoff |
| `etf_book_floor_provenance.json` | 2 | scripts/etf_book_floor_provenance.py, scripts/etf_book_size_rulers_decision.py | evidence_cutoff |
| `etf_book_gate_raise_noise.json` | 2 | scripts/etf_book_book_mde.py, scripts/etf_book_gate_raise_noise.py | evidence_cutoff |
| `etf_book_idle_cash.json` | 8 | scripts/etf_book_book_mde.py, scripts/etf_book_cash_caliber_band.py | asof, evidence_cutoff |
| `etf_book_money_mde.json` | 2 | scripts/etf_book_money_mde.py, scripts/etf_book_seat_mde.py | evidence_cutoff |
| `etf_book_period_slice.json` | 5 | scripts/etf_book_churn_hold.py, scripts/etf_book_month_condition.py | evidence_cutoff |
| `etf_book_raise_arm_noise.json` | 3 | scripts/etf_book_book_mde.py, scripts/etf_book_gate_raise_noise.py | evidence_cutoff |
| `etf_book_rule_null.json` | 2 | scripts/etf_book_production.py, scripts/etf_book_rule_null.py | evidence_cutoff |
| `etf_book_seat_alarm_reach.json` | 2 | scripts/etf_book_gate_raise_price.py, scripts/etf_book_seat_alarm_reach.py | evidence_cutoff |
| `etf_book_spanning.json` | 2 | scripts/etf_book_pre2020.py, scripts/etf_book_universe_lock.py | evidence_cutoff |
| `etf_book_swap_convergence.json` | 2 | scripts/etf_book_swap_convergence.py, scripts/etf_book_swap_effect.py | bar, evidence_cutoff |
| `etf_book_swap_effect.json` | 2 | scripts/etf_book_swap_effect.py, scripts/etf_book_swap_units.py | bar, evidence_cutoff |
| `etf_book_tilt_neutral.json` | 2 | scripts/etf_book_closed_axes.py, scripts/etf_book_tilt_neutral.py | evidence_cutoff |
| `etf_book_vol_estimator_floor.json` | 2 | scripts/etf_book_vol_estimator_floor.py, scripts/etf_book_vol_grid_offset_distribution.py | evidence_cutoff |
| `etf_book_vol_window_edge.json` | 2 | scripts/etf_book_vol_estimator_floor.py, scripts/etf_book_vol_window_edge.py | evidence_cutoff |
| `etf_book_voltarget_phase.json` | 2 | scripts/etf_book_vol_window_phase.py, scripts/etf_book_voltarget_phase.py | evidence_cutoff |
| `etf_book_width_null_production.json` | 2 | scripts/etf_book_width_null_production.py, scripts/etf_book_width_positive_control.py | evidence_cutoff |
| `etf_phase_beta_window.json` | 2 | scripts/etf_book_cash_ladder.py, scripts/etf_phase_beta_window.py | evidence_cutoff |
| `g2_overlap_census_p2.json` | 4 | scripts/g2_overlap_census.py, scripts/g2_slot_old_p1.py | evidence_cutoff |
| `gate_recheck_a158.json` | 5 | scripts/a158_gate_recheck.py, scripts/a158_gate_timing_prescreen.py | evidence_cutoff |
| `grid_sleeve_p1.json` | 3 | scripts/grid_paper.py, scripts/grid_sleeve_p1.py | evidence_cutoff |
| `idx_fut_contract_roll.json` | 3 | scripts/etf_book_ih_hedge.py, scripts/idx_fut_contract_roll.py | evidence_cutoff |
| `portfolio_iv6.json` | 3 | scripts/corr_watch.py, scripts/iv6_portfolio.py | evidence_cutoff |

## 边界（如实）

1. 写者映射是**源码字面匹配**的上界，不是精确依赖图；面和脚本不同名时两边都会漏。
2. `PINNED` 只说明这个面**记了**指纹，不说明它**比了**指纹——比不比要看 check 分支。
3. `says_stale` 是词面存在性，不保证那条分支在该触发时触发（r1935 的反面：有词无腿）。
4. 本件不重算任何收益、不改任何判词，因此不能从它推出任何「结论被污染」。
5. 本件只发布不接线：把补指纹落到共享代码面要看竞争窗（r1907）。
