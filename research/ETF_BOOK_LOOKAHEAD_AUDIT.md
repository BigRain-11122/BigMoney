# The card's headline trades one bar of the future

`2026-12-07T21:49:32+0800` · evidence cutoff **2026-12-07** · 1548 symbols · 5296 bars

## Verdict

**LOOKAHEAD_PRESENT** — the published engine ranks on `score.loc[d]` -- built from bar d's own close and amount -- and then earns open[d]->open[d+1]: the book buys at a price that was set before the information it ranks on. Delaying that information one bar costs 1.33 pp/yr, and the whole ladder is monotone in delay (-2:+15.31, -1:+11.95, +0:+9.46, +1:+8.13, +5:+7.23, +20:+4.89)

## The three arms

| arm | cagr | sharpe | maxdd | vol | bars |
|---|---|---|---|---|---|
| published (card) | 9.46% | 0.978 | -11.32% | 10.16% | 1678 |
| causal (score shifted +1 bar) | 8.13% | 0.848 | -16.64% | 10.21% | 1678 |
| ledger engine, no carry | 8.53% | 0.900 | -12.90% | 10.03% | 1679 |
| ledger engine, ladder3 carry | 9.11% | 0.955 | -12.59% | 10.03% | 1679 |

## The lag ladder — the same rule, moved in time

Negative lag = the score is given bars of the *future*; positive = the book is asked to trade on older information. Nothing else changes (same panel, ranking, cost, overlay).

| lag (bars) | cagr | sharpe | maxdd |
|---|---|---|---|
| -2 | 15.31% | 1.474 | -13.69% |
| -1 | 11.95% | 1.232 | -11.30% |
| +0 | 9.46% | 0.978 | -11.32% |
| +1 | 8.13% | 0.848 | -16.64% |
| +5 | 7.23% | 0.753 | -17.38% |
| +20 | 4.89% | 0.529 | -17.82% |

## Decomposition

- price of the one bar: **1.33 pp/yr**
- mark basis (open-to-open vs close-to-close): -0.40 pp/yr
- repo carry credited by the ledger, absent from the card: 0.58 pp/yr

the three components are priced on separate arms: the first is information ordering, the second is open-to-open vs close-to-close marking around an open fill, the third is the repo ladder the ledger credits and the card does not

Bar level — published vs causal: 1677 overlapping bars, max daily difference 0.0167 at 2025-08-25.

## What is affected

Scripts that price through this ordering (mechanical scan, 163 files):

- `scripts/_r2126bmc_control_probe.py`
- `scripts/_tmp_blend_probe.py`
- `scripts/bench_cash_window_sensitivity.py`
- `scripts/book_mix_resid_etf.py`
- `scripts/book_pair_blend.py`
- `scripts/candidate_year_gate_phases.py`
- `scripts/etf_book_2025_repro.py`
- `scripts/etf_book_admission_eta.py`
- `scripts/etf_book_admit_cost_ladder.py`
- `scripts/etf_book_bakeoff.py`
- `scripts/etf_book_band_ruler.py`
- `scripts/etf_book_benchmark_caliber.py`
- `scripts/etf_book_bootstrap_ci.py`
- `scripts/etf_book_bridge.py`
- `scripts/etf_book_buffer_adoption.py`
- `scripts/etf_book_cadence_jitter.py`
- `scripts/etf_book_cagr_reconcile.py`
- `scripts/etf_book_calendar_book.py`
- `scripts/etf_book_cap_policy_arms.py`
- `scripts/etf_book_capacity_shortfall.py`
- `scripts/etf_book_cash_lock_gap.py`
- `scripts/etf_book_cash_odds.py`
- `scripts/etf_book_cash_rate_flip.py`
- `scripts/etf_book_causal_rebuild.py`
- `scripts/etf_book_churn_hold.py`
- `scripts/etf_book_cohort_age.py`
- `scripts/etf_book_concentration.py`
- `scripts/etf_book_concentration_levers.py`
- `scripts/etf_book_corr_select.py`
- `scripts/etf_book_cost_depth_year.py`
- `scripts/etf_book_cost_tape.py`
- `scripts/etf_book_cost_year_split.py`
- `scripts/etf_book_curve_publish.py`
- `scripts/etf_book_day_concentration.py`
- `scripts/etf_book_derisk_rule.py`
- `scripts/etf_book_derisk_timing.py`
- `scripts/etf_book_dividend_credit.py`
- `scripts/etf_book_do_or_wait.py`
- `scripts/etf_book_drawdown_horizon.py`
- `scripts/etf_book_effective_bets.py`
- `scripts/etf_book_entry_gate.py`
- `scripts/etf_book_entry_lag.py`
- `scripts/etf_book_entry_window_yield.py`
- `scripts/etf_book_exit_liquidity.py`
- `scripts/etf_book_exit_tax.py`
- `scripts/etf_book_fill_venue.py`
- `scripts/etf_book_flip_reach.py`
- `scripts/etf_book_floor_memory.py`
- `scripts/etf_book_forced_hold.py`
- `scripts/etf_book_forward.py`
- `scripts/etf_book_free_day_leverage.py`
- `scripts/etf_book_gate_causal.py`
- `scripts/etf_book_gate_forward_content.py`
- `scripts/etf_book_gate_knobs.py`
- `scripts/etf_book_gate_raise_noise.py`
- `scripts/etf_book_gate_raise_price.py`
- `scripts/etf_book_gold_dependence.py`
- `scripts/etf_book_grid_floor.py`
- `scripts/etf_book_grid_ladder.py`
- `scripts/etf_book_holder_patience.py`
- `scripts/etf_book_holder_patience_pre2020.py`
- `scripts/etf_book_hysteresis.py`
- `scripts/etf_book_idle_cash.py`
- `scripts/etf_book_instrument_concentration.py`
- `scripts/etf_book_lag_yearbook.py`
- `scripts/etf_book_late_sheet_price.py`
- `scripts/etf_book_leverage_budget.py`
- `scripts/etf_book_liquidity_era.py`
- `scripts/etf_book_liquidity_select.py`
- `scripts/etf_book_live_size_provenance.py`
- `scripts/etf_book_lookahead_audit.py`
- `scripts/etf_book_losing_odds.py`
- `scripts/etf_book_lot_ladder.py`
- `scripts/etf_book_money_mde.py`
- `scripts/etf_book_month_concentration.py`
- `scripts/etf_book_nav_envelope.py`
- `scripts/etf_book_open_slicing.py`
- `scripts/etf_book_overnight_gap.py`
- `scripts/etf_book_pair.py`
- `scripts/etf_book_passive_mix.py`
- `scripts/etf_book_phase_atlas.py`
- `scripts/etf_book_phase_k_curve.py`
- `scripts/etf_book_phase_pairing.py`
- `scripts/etf_book_pre2020_voltarget.py`
- `scripts/etf_book_pre2020_vt_arms.py`
- `scripts/etf_book_pre2020_wf.py`
- `scripts/etf_book_prehistory.py`
- `scripts/etf_book_production.py`
- `scripts/etf_book_punctuality.py`
- `scripts/etf_book_raise_arm_noise.py`
- `scripts/etf_book_rebal_adoption.py`
- `scripts/etf_book_rent_horse_race.py`
- `scripts/etf_book_return_attribution.py`
- `scripts/etf_book_rule_k_topup.py`
- `scripts/etf_book_ruler_forward.py`
- `scripts/etf_book_scale_floor.py`
- `scripts/etf_book_search_rent.py`
- `scripts/etf_book_seat_hold.py`
- `scripts/etf_book_seat_mde.py`
- `scripts/etf_book_sleeve_cap.py`
- `scripts/etf_book_sleeve_cap_phases.py`
- `scripts/etf_book_sleeve_gate.py`
- `scripts/etf_book_sleeve_paths.py`
- `scripts/etf_book_spanning.py`
- `scripts/etf_book_spanning_pre2020.py`
- `scripts/etf_book_split_audit.py`
- `scripts/etf_book_stagger_publish.py`
- `scripts/etf_book_survivorship_hole.py`
- `scripts/etf_book_tearsheet.py`
- `scripts/etf_book_tilt_neutral.py`
- `scripts/etf_book_tsmom.py`
- `scripts/etf_book_underwater.py`
- `scripts/etf_book_underwater_ticket_book.py`
- `scripts/etf_book_universe_birth.py`
- `scripts/etf_book_universe_leg_impact.py`
- `scripts/etf_book_universe_lock.py`
- `scripts/etf_book_vol_causal.py`
- `scripts/etf_book_vol_causal_pin.py`
- `scripts/etf_book_vol_causal_seed.py`
- `scripts/etf_book_vol_causal_stress.py`
- `scripts/etf_book_vol_causal_warmup.py`
- `scripts/etf_book_vol_promise.py`
- `scripts/etf_book_vol_target_gate.py`
- `scripts/etf_book_vol_target_tracking.py`
- `scripts/etf_book_vol_window_edge.py`
- `scripts/etf_book_vol_window_phase.py`
- `scripts/etf_book_volgate.py`
- `scripts/etf_book_voltarget_lag.py`
- `scripts/etf_book_vt_ladder.py`
- `scripts/etf_book_vt_phases.py`
- `scripts/etf_book_weight_scheme.py`
- `scripts/etf_book_width_cross.py`
- `scripts/etf_book_width_curve.py`
- `scripts/etf_book_width_curve_bare.py`
- `scripts/etf_book_width_neighbors.py`
- `scripts/etf_book_width_null_production.py`
- `scripts/etf_book_width_positive_control.py`
- `scripts/etf_book_width_return.py`
- `scripts/etf_book_width_vol_tradeoff.py`
- `scripts/etf_book_window_decomp.py`
- `scripts/etf_book_window_split.py`
- `scripts/etf_book_winner_frame_audit.py`
- `scripts/etf_book_wrapper_year_gate.py`
- `scripts/etf_book_year_attribution.py`
- `scripts/etf_book_year_boundary.py`
- `scripts/etf_book_year_caliber.py`
- `scripts/etf_book_year_gate.py`
- `scripts/etf_book_year_gate_idlecarry.py`
- `scripts/etf_book_year_line_reach.py`
- `scripts/etf_equity_alpha.py`
- `scripts/etf_nobond_cash_leg.py`
- `scripts/etf_nobond_vt.py`
- `scripts/etf_robust_pf.py`
- `scripts/etf_vol_calibration.py`
- `scripts/etf_vol_delivery_audit.py`
- `scripts/etf_vol_target_sweep.py`
- `scripts/futures_tsmom_probe.py`
- `scripts/idx_fut_carry_risk.py`
- `scripts/rebalance_day_funding.py`
- `scripts/two_book_blend.py`
- `scripts/two_book_exposure_overlap.py`
- `scripts/two_book_joint_drawdown.py`
- `scripts/verified_lines_money_year.py`

## Honest limits

- The causal arm is the same rule with its information delayed one bar. It is an upper bound on the defect, not a corrected production number: a causal redesign of the signal may recover part of the difference.
- The ledger arm marks to close around an open fill; the causal arm marks open-to-open. That basis gap is reported separately and is *not* part of the look-ahead number.
- One panel, one window, the survivor pool inherited from the card.
