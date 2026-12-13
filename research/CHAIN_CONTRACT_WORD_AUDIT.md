# 哪些链腿永远不会自己好

> 生成 2026-12-13T19:57:09+0800 ｜ 链 `Tools\s6_chain_bmc.py` ｜ 580 腿 / 318 条带写者的腿

## 一句话

链只在探针自己印出 **STALE**（或“face missing”）时才付钱重生一张面（r1934/r1850 判例，这条规矩是对的——放宽它等于用重生把真缺陷抹掉）。于是凡是把「上游动了」写成 “behind / moved / advanced” 而从不写 STALE 的腿，就成了**永久红**：写者永远不会被买，面停在旧 bar 上，只有人手动跑一次才会绿。

读数：**318 条带写者的腿里 30 条不会说那个词，其中今天红着、且无法自愈的 0 条**。判词 **STRUCTURAL_RISK_ONLY**。

## 逐腿

| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |
|---|---|---|---|---|
| alias_census | `scripts/etf_alias_census.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "families": 38, "chains": 37} |
| alias_stability | `scripts/etf_alias_stability.py` | CURRENT | （一个都没有） | {"artifact": "etf_alias_stability", "ok": true, "problems": [], "n_pairs": 666, "verdict": "WINDOW_LUCK"} |
| astock_resid_veto_book_risk | `scripts/astock_resid_veto_book_risk.py` | CURRENT | （一个都没有） | CHECK_OK verdict=VETO_ADDS_RETURN_ONLY cagr_a=0.1088 cagr_b=0.1521 sharpe_a=0.482 sharpe_b=0.603 dd_a=-0.2959 dd_b=-0.29 |
| astock_resid_veto_book_sticky | `scripts/astock_resid_veto_book_sticky.py` | CURRENT | （一个都没有） | CHECK_OK verdict=HOLD_MATCHES_TRADING_PICK_IS_NOISE cutoff=2026-12-04 ratio=0.937 pct=62.7 |
| astock_resid_veto_ic_year | `scripts/astock_resid_veto_ic_year.py` | CURRENT | （一个都没有） | CHECK_OK verdict=IC_DECAYS pooled_ic=-0.0605 t=-4.71 neg_share=0.72 |
| astock_resid_veto_layer | `scripts/astock_resid_veto_layer.py` | CURRENT | （一个都没有） | OK cutoff 2026-12-11 == panel frontier 2026-12-11, coverage 0.999 vs sample 1.000 (sample 40 files) |
| astock_resid_veto_risk_cap | `scripts/astock_resid_veto_risk_cap.py` | CURRENT | （一个都没有） | CHECK_OK verdict=CAP_COSTS_TOO_MUCH timing=VOL_TIMING_ADDS_NOTHING raw_cagr=0.1521 raw_dd=-0.2912 arms=8 |
| astock_resid_veto_roll | `scripts/astock_resid_veto_roll.py` | CURRENT | （一个都没有） | CHECK_OK verdict=WITHIN_NORMAL_TROUGH W=6 net=0.4305pp t=4.12 pct=0.64 blocks=11 streak=3 |
| astock_resid_veto_size_dense | `scripts/astock_resid_veto_size_dense.py` | CURRENT | （一个都没有） | CHECK_OK verdict=PHASE_LUCK base_t=2.21 dense_naive_t=4.04 dense_nw_t=2.52 dense_phase_min_t=1.41 |
| astock_resid_veto_size_era | `scripts/astock_resid_veto_size_era.py` | CURRENT | （一个都没有） | CHECK_OK verdict=EDGE_EVERY_YEAR focus=small pooled=0.3489pp t=5.72 years=6/6 top=2024@0.25 |
| astock_resid_veto_size_split | `scripts/astock_resid_veto_size_split.py` | CURRENT | （一个都没有） | CHECK_OK verdict=VETO_LIVES_IN_SMALL_CAP periods=74 edge=0.2680pp |
| astock_resid_veto_year_cost | `scripts/astock_resid_veto_year_cost.py` | CURRENT | （一个都没有） | CHECK_OK verdict=EDGE_SURVIVES_COST focus=small gross=0.3490pp net=0.3207pp cost=0.0282pp t_net=5.25 |
| astock_veto_coverage_noise | `scripts/astock_veto_coverage_noise.py` | CURRENT | （一个都没有） | OK cutoff 2026-12-11 == veto face cutoff, eligible names 4997 agree [upstream self-reports orderable (a settled word, no |
| basis_timing_basket | `scripts/basis_timing_basket.py` | CURRENT | （一个都没有） | {"ok": true, "evidence_cutoff": "2026-12-11", "verdict": "BASKET_THIN"} |
| basis_timing_cash | `scripts/paper_basis_timing_cash.py` | CURRENT | （一个都没有） | OK: 4 products, cutoff 2026-12-11, verdict CASH_LEG_MOVES_THE_VERDICT |
| basis_timing_control | `scripts/basis_timing_control.py` | CURRENT | （一个都没有） | CHECK OK: 4 product(s) reproduce; page block matches |
| basis_timing_frames | `scripts/basis_timing_frames.py` | CURRENT | （一个都没有） | CHECK OK: 2 product(s), frames and bridge reproduce, page block byte-equal |
| bench_cash_yardstick | `scripts/bench_cash_yardstick.py` | CURRENT | （一个都没有） | CHECK OK: 18 faces / 22 arms re-derived from the cash tape |
| bench_census_arm_contradiction | `scripts/bench_census_arm_contradiction.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE inputs moved: face 8f6e1ba3f9744c0e… vs disk 3444f3e332437653… -> re-derive |
| bench_cmdty_capacity | `scripts/bench_cmdty_capacity.py` | CURRENT | （一个都没有） | OK results\bench_cmdty_capacity.json re-derives (modulo generated) |
| bench_cmdty_impact_funding | `scripts/bench_cmdty_impact_funding.py` | CURRENT | （一个都没有） | CHECK OK: 2 arm(s), verdict=NET_SURVIVES_THE_TWO_COSTS, reproduction={'250d': True, '120d': True} |
| bench_cmdty_open_capital | `scripts/bench_cmdty_open_capital.py` | CURRENT | （一个都没有） | OK results\bench_cmdty_open_capital.json re-derives (modulo generated) |
| bench_face_verdict_cost | `scripts/bench_face_verdict_cost.py` | CURRENT | （一个都没有） | OK results\bench_face_verdict_cost.json re-derives byte-for-byte (modulo generated) |
| bench_verdict_book | `scripts/bench_verdict_book.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: inputs moved since this book was published (source_digest 6c3dfd26dda3 -> 1b586e223256); rebuild pays for the new |
| book_2025_repro | `scripts/etf_book_2025_repro.py` | CURRENT | （一个都没有） | check OK: verdict PHASE_FRAGILE, beta BETA_EXPLAINS |
| book_mix_resid_etf | `scripts/book_mix_resid_etf.py` | CURRENT | （一个都没有） | CHECK_OK  rho=0.1388141711421357  verdict=MIX_IS_DIVERSIFICATION_ONLY  cutoff=2026-11-11 |
| book_mix_resid_placebo | `scripts/book_mix_resid_placebo.py` | CURRENT | （一个都没有） | check OK: verdict=MIX_GAIN_IS_ARITHMETIC p=0.8904109589041096 rotations=73 |
| book_page_inputs | `Tools/probe_book_page_inputs.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: LIVE-BOOK-20261211.json is older than 3 of the 68 faces it quotes -- worst results/etf_book_grid_ladder.json by 9 |
| book_pair_blend | `scripts/book_pair_blend.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "window": "2026-12-11", "verdict": "DIVERSIFICATION_PAYS"} |
| book_pair_cushion_regime | `scripts/book_pair_cushion_regime.py` | CURRENT | （一个都没有） | {"ok": true, "verdict": "CUSHION_DIFFERENCE_NOT_SEPARABLE", "problems": [], "kind": "CHECK OK"} |
| book_pair_rebalance | `scripts/book_pair_rebalance.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "target_w_cb": 0.3, "verdict": "REBALANCE_PAYS"} |
| book_pair_sleeve_premium | `scripts/book_pair_sleeve_premium.py` | CURRENT | （一个都没有） | {"ok": true, "verdict": "THE_ANSWER_DEPENDS_ON_WHICH_RULER", "problems": [], "kind": "CHECK OK"} |
| book_pair_sleeve_turnover | `scripts/book_pair_sleeve_turnover.py` | CURRENT | （一个都没有） | {"ok": true, "verdict": "THE_SWAP_ALONE_CAN_CHANGE_THE_BUCKET", "problems": [], "kind": "CHECK OK"} |
| book_pair_split_ci | `scripts/book_pair_split_ci.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "CUSHION_SEPARABLE_POSITIVE"} |
| book_pair_weight_rule | `scripts/book_pair_weight_rule.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "target_w_cb": 0.3, "verdict": "THE_RULE_LOSES_TO_HOLDING_THE_SPLIT"} |
| book_pair_worst_windows | `scripts/book_pair_worst_windows.py` | CURRENT | （一个都没有） | {"ok": true, "problems": []} |
| book_pair_years | `scripts/book_pair_years.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "years": 7, "cutoff": "2026-12-11", "verdict": "DIVERSIFICATION_CUSHIONS_CB_DOWN_YEARS"} |
| cadence_cell_independence | `scripts/etf_book_cadence_cell_independence.py` | CURRENT | （一个都没有） | CHECK_OK CELL_INDEPENDENCE_CONSISTENT copies=14 verdict=WIDENING_IS_NOT_STRUCTURAL |
| cadence_comparable | `scripts/etf_book_cadence_comparable.py` | CURRENT | （一个都没有） | CHECK OK 5 rungs, 200 matched pairs, word=MATCHED_SIGN_HOLDS / MATCHED_SEPARATION_FAILS / CROSS_SET_OVERSTATES_BY_3.34x  |
| cadence_regime_split | `scripts/etf_book_cadence_regime_split.py` | CURRENT | （一个都没有） | CHECK_OK REGIME_SPLIT_CONSISTENT cells=142 holes=50 |
| cadence_start_dates | `scripts/etf_book_cadence_start_dates.py` | CURRENT | （一个都没有） | CHECK OK 44 cells, 22 starts, to_cutoff median -2.450 pp, one-year median 0.060 pp |
| capacity_caveat_drift_audit | `scripts/capacity_caveat_drift_audit.py` | CURRENT | （一个都没有） | CHECK OK verdict=CAVEAT_AGREES_WITH_BODY_AND_RECOMPUTE A=17/60 B=8/60 cutoff=2026-12-11 |
| capacity_edge | `scripts/etf_book_capacity_edge.py` | CURRENT | （一个都没有） | {"ok": true, "problems": []} |
| capacity_shortfall_write | `scripts/etf_book_capacity_shortfall.py` | CURRENT | （一个都没有） | check ok verdict=CAPACITY_BINDS_AT_NEGLIGIBLE_COST published=CAPACITY_BINDS_AT_NEGLIGIBLE_COST f_rows_check=84 bad=0 lad |
| capacity_ticket | `scripts/etf_book_capacity_ticket.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "TRADABLE_IN_EVERY_READ_SESSION"} |
| capital_marginal_road | `scripts/capital_marginal_road.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE inputs moved: results/idx_fut_roll_cost.json, results/idx_fut_carry_open_capital.json |
| capital_substitution | `scripts/capital_substitution.py` | CURRENT | （一个都没有） | -- check OK |
| capital_two_legs | `scripts/capital_two_legs.py` | CURRENT | （一个都没有） | CHECK OK: face agrees with both quoted faces (cutoff 2026-12-11) |
| capital_two_legs_risk | `scripts/capital_two_legs_risk.py` | CURRENT | （一个都没有） | CHECK OK: corr -0.0421, blend 8.96%/SR 2.060 vs arithmetic 8.93%/SR 1.358, placebo p=0.0858, verdict BLEND_GAIN_IS_INCON |
| capital_union_decision | `scripts/capital_union_decision.py` | CURRENT | （一个都没有） | OK: face matches a fresh rebuild |
| card12_capacity_toll | `scripts/etf_book_card12_capacity_toll.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: production moved since the face was cut (the face is one generation old; the chain pays one rebuild) |
| carry_risk_dial_vs_book | `scripts/carry_risk_dial_vs_book.py` | CURRENT | （一个都没有） | CHECK_OK carry_risk_dial_vs_book (verdict DIAL_FITS_THE_BEST_SESSION_ONLY, same-size SAME_SIZE_BREACHES_THE_WORST_SESSIO |
| cash_carry | `scripts/etf_book_cash_carry.py` | CURRENT | （一个都没有） | CHECK OK: carry +0.4300pp/yr at 35.9% cash, verdict=CASH_CARRY_IS_UNPRICED_MONEY, no_cash matches the published book |
| cash_roll_today | `scripts/etf_book_cash_roll_today.py` | CURRENT | （一个都没有） | { |
| cash_shelf_build_out_plan | `scripts/cash_shelf_build_out_plan.py` | CURRENT | （一个都没有） | CHECK OK  5 rows re-derived from the panel and r2041 |
| cash_shelf_catchup_rotation | `scripts/cash_shelf_catchup_rotation.py` | CURRENT | （一个都没有） | CHECK OK results/cash_shelf_catchup_rotation.json (6 configs, 119 rebalances) |
| cash_shelf_inflight_carry | `scripts/cash_shelf_inflight_carry.py` | CURRENT | （一个都没有） | CHECK OK  5 shelves, 17 priced shelf-tier rows, evidence_cutoff 2026-12-11 |
| cb_book_ticket_floor | `scripts/cb_book_ticket_floor.py` | CURRENT | （一个都没有） | CHECK OK: priced on panel bar 2026-12-11 (20 names), stamp matches |
| cb_dual_low_credit_proxy_floor | `scripts/cb_dual_low_credit_proxy_floor.py` | CURRENT | （一个都没有） | check ok (verdict=FLOOR_COSTS_RETURN_CUTS_DRAWDOWN cutoff=2026-12-11 arms=11) |
| cb_dual_low_seasoning | `scripts/cb_dual_low_seasoning.py` | CURRENT | （一个都没有） | [check] CHECK OK verdict=SEASONING_NEITHER_HELPS_NOR_HURTS best=excl_lt_60 +0.18pp cutoff=2026-12-11 |
| cb_dual_low_young_sleeve_ladder | `scripts/cb_dual_low_young_sleeve_ladder.py` | CURRENT | （一个都没有） | [check] CHECK OK DIVERSIFICATION_IS_CHEAP cstar=60 diff={'0': 2.3393, '1': -0.0471, '2': 1.6818, '3': 4.2741} cross_r279 |
| cb_dual_low_young_sleeve_mix | `scripts/cb_dual_low_young_sleeve_mix.py` | CURRENT | （一个都没有） | [check] CHECK OK verdict=MIX_GAIN_IS_ARITHMETIC best_w=0.3 corr=0.5238 |
| cb_dual_low_young_sleeve_risk | `scripts/cb_dual_low_young_sleeve_risk.py` | CURRENT | （一个都没有） | [check] face cutoff=2026-12-11 panel cutoff=2026-12-11 -> fresh |
| cb_dual_low_young_sleeve_sheet | `scripts/cb_dual_low_young_sleeve_sheet.py` | CURRENT | （一个都没有） | [check] CHECK OK EXECUTABLE_IN_WALLET_BAND k=16 lo=11305 hi=143746086 ceiling=60 rot=+3/-3 |
| ceo_page_answer_book | `scripts/ceo_live_usage.py` | CURRENT | （一个都没有） | ceo_live_usage: OK -- the page is at least as new as all 59 face(s) it quotes |
| ceo_page_card_days | `scripts/etf_book_ceo_page.py` | CURRENT | （一个都没有） | page 2026-12-12 / priced 2026-12-11 / cut 2026-12-11 |
| ceo_page_ticket_days | `scripts/etf_book_ceo_page.py` | CURRENT | （一个都没有） | page 2026-12-12 / priced 2026-12-11 / cut 2026-12-11 |
| ceo_page_wallet_ride | `Tools/probe_ceo_page_wallet_ride.py` | CURRENT | （一个都没有） | OK page is at least as new as the ride face (60683s margin) |
| chain_contract_checkonly_audit | `scripts/chain_contract_checkonly_audit.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "CHECKONLY_SOURCE_BLOCKED", "n_red": 1, "n_probed": 262, "n_checkonly": 262} |
| chain_contract_word_audit | `scripts/chain_contract_word_audit.py` | SELF_NOT_PROBED | （一个都没有） | this is the audit itself; the chain runs its check after this face is written, so a sweep may not read it mid-run |
| daily_report_day_words | `scripts/daily_report_day_words.py` | CURRENT | （一个都没有） | verdict PRINTED_DATES_AGREE / page 2026-12-13 / bar 2026-12-11 / day-word lines 3 (self-dated 3 / undated 0) |
| delivery_census | `Tools/delivery_census.py` | CURRENT | （一个都没有） | DELIVERY-CENSUS CHECK OK verdict=UNSHIPPED_FACES_PRESENT unshipped=765 twins=0 |
| deploy_price_write | `scripts/etf_book_deploy_price.py` | CURRENT | （一个都没有） | [check] 3 scenario(s) re-derived, 0 mismatch |
| divlowvol_panel_freshness | `scripts/divlowvol_panel_freshness.py` | CURRENT | （一个都没有） | DIVLOWVOL-PANEL OK rc=0 |
| divlowvol_rebalance_gap | `scripts/divlowvol_rebalance_gap.py` | CURRENT | （一个都没有） | CHECK_OK gap -0.85pp DELAY_GAIN_PP window 2026-12-01..2026-12-11 |
| do_or_wait | `scripts/etf_book_do_or_wait.py` | CURRENT | （一个都没有） | PASS nobond_vt08: control replays the engine |
| entry_price_write | `scripts/etf_book_entry_price.py` | CURRENT | （一个都没有） | {"ok": true, "verdict": "ENTRY_PRICE_IS_THE_COMMISSION_FLOOR", "rungs": 8, "problems": []} |
| era_capacity_write | `scripts/etf_book_era_capacity.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "LINE_CROSSED_INSIDE_THE_WINDOW"} |
| era_grid_write | `scripts/etf_book_era_grid.py` | CURRENT | （一个都没有） | {"ok": true, "state": "ADMIT_AT_EVERY_PHASE", "anchors": 11, "evidence_cutoff": "2026-12-11", "eras": 4} |
| era_roster_write | `scripts/etf_book_era_roster.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "repro": {"checked": 11, "mismatched": []}} |
| etf_book_2026_recurrence | `scripts/etf_book_2026_recurrence.py` | CURRENT | （一个都没有） | PASS: identity gap 0, every year re-adds, calibers reproduce |
| etf_book_admission_gap | `scripts/etf_book_admission_gap.py` | CURRENT | （一个都没有） | OK verdict=NONE_PASSES_THE_FIRST_DOOR candidates=4 rows_re-derive_from_receipts |
| etf_book_ahead_day_weight | `scripts/etf_book_ahead_day_weight.py` | CURRENT | （一个都没有） | OK: results/etf_book_ahead_day_weight.json re-derives (AHEAD_DAY_IS_FLAT, ahead=1) |
| etf_book_arms_signflip | `scripts/etf_book_arms_signflip.py` | CURRENT | （一个都没有） | sign-flip face matches a rebuild: 3/3 REJECTs stand (2026-12-11) |
| etf_book_atlas_family | `scripts/etf_book_atlas_arms_rebuild.py` | CURRENT | （一个都没有） | CHECK OK: 11 arm faces priced one world 6ff63f26e825bf3a (bar 2026-12-11, spanning) |
| etf_book_atlas_toll_ladder | `scripts/etf_book_atlas_toll_ladder.py` | CURRENT | （一个都没有） | OK: toll ladder ORDERING_NEVER_CLEARS_ITS_BAND (5 rungs, break-even None bp) / buffer ladder SINGLE_RUNG_CROSSING_IS_ONE |
| etf_book_band_ruler | `scripts/etf_book_band_ruler.py` | CURRENT | （一个都没有） | check OK (this face is self-consistent): published verdict=ROWS_NOT_COMPARABLE / window +4.42pp, universe +0.43pp, order |
| etf_book_benchmark_caliber | `scripts/etf_book_benchmark_caliber.py` | CURRENT | （一个都没有） | CHECK_OK verdict=EXCESS_SURVIVES_ONE_RULER max_shrink=+1.07pp comparisons_moved=4 |
| etf_book_beta_delivery_policy | `scripts/etf_book_beta_delivery_policy.py` | CURRENT | （一个都没有） | CHECK_OK MIN_POLICY_IS_THE_GRADED_BETA_AND_IT_IS_NOT_THE_SHORTFALL / window=LONG_WINDOW_DIFFERS_BUT_NEVER_BINDS cutoff=2 |
| etf_book_beta_estimator_hitrate | `scripts/etf_book_beta_estimator_hitrate.py` | CURRENT | （一个都没有） | CHECK_OK: EXPANDING_CLOSEST_ON_LOW_POWER cutoff=2026-12-04 |
| etf_book_beta_estimator_spread | `scripts/etf_book_beta_estimator_spread.py` | CURRENT | （一个都没有） | CHECK_OK: FACES_ARE_THE_SAME_RULER cutoff=2026-12-04 band=0.1716pp |
| etf_book_beta_holding_ruler | `scripts/etf_book_beta_holding_ruler.py` | CURRENT | （一个都没有） | CHECK_OK verdict=RULERS_DISAGREE windows=4 basis=ledger_panel_repair_flips |
| etf_book_beta_menu | `scripts/etf_book_beta_menu.py` | CURRENT | （一个都没有） | etf_book_beta_menu check: CHECK OK (ticket on 2026-12-11) |
| etf_book_beta_reachability | `scripts/etf_book_beta_reachability.py` | CURRENT | （一个都没有） | CHECK OK: 4 tiers, H=250, 34 points, eff=2.72 |
| etf_book_binding_leg_swap | `scripts/etf_book_binding_leg_swap.py` | CURRENT | （一个都没有） | CHECK OK legs=12/12 ceiling 1,792,252 -> 6,470,890 verdict=LEG_NEVER_PRICED_BY_HISTORY |
| etf_book_block_length | `scripts/etf_book_nav_envelope.py` | CURRENT | （一个都没有） | OK: 8 block arms re-judged against their own rows (1, 5, 10, 20, 40, 60, 120, 250) |
| etf_book_bond_bear_stress | `scripts/etf_book_bond_bear_stress.py` | CURRENT | （一个都没有） | check ok: 4 arms, base 8.95% -> flat 7.72%, gate 0.0 |
| etf_book_brake_sensitivity | `scripts/etf_book_brake_sensitivity.py` | CURRENT | （一个都没有） | {"label": "raw", "cagr": 0.1284, "sharpe": 0.9, "maxdd": -0.2608, "fires_n": 0, "halted_days": 0} |
| etf_book_buffer_adoption | `scripts/etf_book_buffer_adoption.py` | CURRENT | （一个都没有） | buffer-adoption face OK (cutoff 2026-12-11, verdict COST_KNOB_ONLY, 60 cells) |
| etf_book_buffer_floor | `scripts/etf_book_phase_atlas_arms.py` | CURRENT | （一个都没有） | floor face matches its own sources on cutoff 2026-12-11: UNREACHABLE_BY_CONSTRUCTION (k required 5.434) |
| etf_book_buffer_price_of_size | `scripts/etf_book_buffer_price_of_size.py` | CURRENT | （一个都没有） | CHECK OK: 4 arms, 80 cells, cost_ref=20.26bp at 10M |
| etf_book_buffer_readback | `scripts/etf_book_phase_atlas_arms.py` | CURRENT | （一个都没有） | readback matches its own sources: REFUTED (predicted +0.349, observed +0.677) |
| etf_book_cagr_reconcile | `scripts/etf_book_cagr_reconcile.py` | CURRENT | （一个都没有） | reconcile OK cutoff=2026-12-11 card=9.54% ticket=13.09% total=3.55pp interaction=-1.23pp |
| etf_book_cap_beta_power | `scripts/etf_book_cap_beta_power.py` | CURRENT | （一个都没有） | CHECK OK |
| etf_book_cap_trim_toll | `scripts/etf_book_cap_trim_toll.py` | CURRENT | （一个都没有） | CHECK OK |
| etf_book_capacity_at_question | `scripts/etf_book_capacity_at_question.py` | CURRENT | （一个都没有） | CHECK OK verdict=PARTICIPATION_CAP_BINDS_FIRST required_cap=1.6112% headroom=80.9x |
| etf_book_capacity_ladder | `scripts/etf_book_capacity_ladder.py` | CURRENT | （一个都没有） | CHECK OK rungs=6 ceiling 1,792,252 -> 22,944,115 verdict=HELD_LEGS_ARE_NOT_WHERE_CAPACITY_STOPS |
| etf_book_capacity_partial_fill | `scripts/etf_book_capacity_partial_fill.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "PARTIAL_KEEPS_MORE_THAN_DEFER"} |
| etf_book_capacity_production_fills | `scripts/etf_book_capacity_production_fills.py` | CURRENT | drift | selftest 12/12 PASS |
| etf_book_capacity_ruler_matrix | `scripts/etf_book_capacity_ruler_matrix.py` | CURRENT | drift | selftest 14/14 PASS |
| etf_book_capacity_slot_vs_sum | `scripts/etf_book_capacity_slot_vs_sum.py` | CURRENT | （一个都没有） | CHECK OK: C1_FAILS_ON_BOTH_RULERS / sum 5704149 vs slot 5704018 / C1 sum=False slot=False |
| etf_book_capacity_worst_day | `scripts/etf_book_capacity_worst_day.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "NO_REBALANCE_CLEARS_THE_GATE"} |
| etf_book_capital_confirmation | `scripts/etf_book_capital_confirmation.py` | CURRENT | （一个都没有） | CHECK OK (MATCH) |
| etf_book_capital_corridor | `scripts/etf_book_capital_corridor.py` | CURRENT | （一个都没有） | CHECK OK levels=3 carriers=[16, 11, 1] ceiling=N40_R20_VT08 |
| etf_book_capital_yield | `scripts/etf_book_capital_yield.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | CHECK STALE: inputs moved -> equity_face |
| etf_book_ceiling_binding_quality | `scripts/etf_book_ceiling_binding_quality.py` | CURRENT | （一个都没有） | CHECK OK cutoff=2026-12-11 verdict=CEILING_SITS_ON_A_RECURRING_DRY_NAME c120=13,881,650 deep=True |
| etf_book_ceiling_flip_calendar | `scripts/etf_book_ceiling_flip_calendar.py` | CURRENT | （一个都没有） | CHECK OK ceiling=1388.2 万 binding=159758@2026-08-17 flips=2 |
| etf_book_ceiling_independent_ruler | `scripts/etf_book_ceiling_independent_ruler.py` | CURRENT | （一个都没有） | CHECK OK: ceiling 13,881,650 (binding 159758 on 2026-08-17) invested 5,582,325 paths will agree (diff 0.0) n_hold 5 bar  |
| etf_book_ceiling_print_fragility | `scripts/etf_book_ceiling_print_fragility.py` | CURRENT | （一个都没有） | CHECK OK ceiling=13,881,650 move=8.28% verdict=CEILING_SITS_ON_A_SHELF |
| etf_book_cell_overlap_witness | `scripts/etf_book_cell_overlap_witness.py` | CURRENT | （一个都没有） | CHECK OK cells=16 verdict=ONE_LIST_PRINTED_N_TIMES quartet_over_widest=0.2136 |
| etf_book_class_beta_split | `scripts/etf_book_class_beta_split.py` | CURRENT | （一个都没有） | [check] priced on TICKET-2026-12-11.json (newest ticket), beta_hat 0.437991 -- in step |
| etf_book_class_cap_year_axis | `scripts/etf_book_class_cap_year_axis.py` | CURRENT | drift | CHECK OK: cell=N35_R20 rungs=6 verdict=CAP_DOES_NOT_FIX_THE_YEAR_GATE cheapest=None |
| etf_book_class_weight_by_width | `scripts/etf_book_class_weight_by_width.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "WIDTH_BUYS_EQUITY", "arm": "N35_R20", "owner": "equity"} |
| etf_book_closed_axes | `scripts/etf_book_closed_axes.py` | CURRENT | （一个都没有） | check ok: verdict=NO_AXIS_REACHES_THE_FLOOR axes=4/4 sentence=215 chars |
| etf_book_cohort_age | `scripts/etf_book_cohort_age.py` | CURRENT | （一个都没有） | CHECK OK arms=6 universe=1550 verdict=SURVIVES_HISTORY_CUT mature3_gap=-0.96pp |
| etf_book_commodity_floor_attribution | `scripts/etf_book_commodity_floor_attribution.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "FLOOR_TOO_SMALL_TO_MATTER", "arm": 0.15} |
| etf_book_cost_depth_year | `scripts/etf_book_cost_depth_year.py` | CURRENT | （一个都没有） | CHECK OK: cutoff 2026-12-11, verdict=DEPTH_TURNS_THIN_YEAR_NEGATIVE |
| etf_book_cost_tape | `scripts/etf_book_cost_tape.py` | CURRENT | （一个都没有） | {"check": "OK", "problems": [], "verdict": "CONSERVATIVE / SURVIVES"} |
| etf_book_day_delta | `scripts/etf_book_day_delta.py` | CURRENT | （一个都没有） | check OK: verdict=DATA_ADVANCED moved=11114 unexplained=0 (re-derived from the published pages) |
| etf_book_dca_day_offset | `scripts/etf_book_dca_day_offset.py` | CURRENT | （一个都没有） | check CHECK OK DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER spread=0.06pp gap_share=0.00 starts=57 |
| etf_book_defense_spells | `scripts/etf_book_defense_spells.py` | CURRENT | （一个都没有） | CHECK OK 17 spells, 1682 bars, defensive 54.8% |
| etf_book_delivery_arm_excess | `scripts/etf_book_delivery_arm_excess.py` | CURRENT | （一个都没有） | check ok: DELIVERY_SHAPE_DIFFERS_FROM_WIDTH, delivery ARM_MIXED, 57 windows, reproduction drift cagr 0.0e+00 |
| etf_book_dividend_credit | `scripts/etf_book_dividend_credit.py` | CURRENT | （一个都没有） | check ok: lag1 credit +0.32 pp/yr, coverage 27.2%, verdict DIVIDENDS_ARE_NOISE |
| etf_book_drawdown_horizon | `scripts/etf_book_drawdown_horizon.py` | CURRENT | （一个都没有） | check OK  verdict=FULL_PATH_DEPTH_IS_MOSTLY_TIME  n_boot=2000  cutoff=2026-11-27 |
| etf_book_drawdown_mechanism | `scripts/etf_book_drawdown_mechanism.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "THE_RANKING_MADE_IT_WORSE", "lever": "BETA_CAP_DOES_NOT_PAY_FOR_ITSELF", "windo |
| etf_book_elected_ruler_phases | `scripts/etf_book_elected_ruler_phases.py` | CURRENT | （一个都没有） | CHECK OK books=4 headline=REFUSAL_SURVIVES_ON_EVERY_PHASE cutoff=2026-12-11 |
| etf_book_exposure_crowding | `scripts/etf_book_exposure_crowding.py` | CURRENT | （一个都没有） | CHECK OK (2026-11-30, drop=MIXED, crowding=CONCENTRATED_ENTRIES) |
| etf_book_exposure_ladder | `scripts/etf_book_exposure_ladder.py` | CURRENT | （一个都没有） | CHECK OK: CONSTANT_LADDER_DOMINATES (best fixed const_0.70, 3/4 phases) |
| etf_book_exposure_timing | `scripts/etf_book_exposure_timing.py` | CURRENT | （一个都没有） | CHECK OK: TIMING_SUBTRACTS (timing -1.08pp) |
| etf_book_factor_survival | `scripts/etf_book_factor_survival.py` | CURRENT | drift, changed | check OK: verdict=SURVIVORS_EARN_LESS cutoff=2026-12-11 factors=6 survivors=5 source_check=SOURCE_DOES_NOT_MATCH_TODAY |
| etf_book_fill_venue | `scripts/etf_book_fill_venue.py` | CURRENT | moved, drift | CHECK OK: INFORMATION_DOMINATES (gap +1.14pp, recovered -0.03pp, share -0.0263, budget NONE) |
| etf_book_fill_window_beta | `scripts/etf_book_fill_window_beta.py` | CURRENT | （一个都没有） | CHECK OK: 2 capitals, cutoff 2026-12-11, verdicts KNEE_SURVIVES_BETA_NEUTRAL_ON_A_PLATEAU, KNEE_SURVIVES_BETA_NEUTRAL_ON |
| etf_book_fill_window_price | `scripts/etf_book_fill_window_price.py` | CURRENT | （一个都没有） | CHECK OK: 2 capitals, cutoff 2026-12-11, verdicts THREE_DAYS_IS_THE_KNEE, THREE_DAYS_IS_THE_KNEE |
| etf_book_floor_refresh_cadence | `scripts/etf_book_floor_refresh_cadence.py` | CURRENT | （一个都没有） | CHECK_OK GAP_IS_A_FORWARD_LABEL grid=20/20 relabel=1 frozen=18/2.5685pp |
| etf_book_forward_capacity | `scripts/etf_book_forward_capacity.py` | CURRENT | （一个都没有） | CHECK OK verdict=NO_PENDING_DECISION ledger_sha16=6efee90459ba41be |
| etf_book_forward_ticket | `scripts/etf_book_forward_ticket.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | CHECK STALE: the ledger moved since this sheet was written |
| etf_book_forward_vs_cash | `scripts/etf_book_forward_vs_cash.py` | CURRENT | （一个都没有） | CHECK OK 2026-12-11 book=0.995452 cash=1.001666 spread=-62.1bp |
| etf_book_free_day_leverage | `scripts/etf_book_free_day_leverage.py` | CURRENT | （一个都没有） | CHECK_OK verdict=FREE_DAY_SCALES_WITH_LEVERAGE ratio=2.5836 selection=+0.80pp leverage=+0.25pp shares=0.75/0.23 |
| etf_book_grid_floor | `scripts/etf_book_grid_floor.py` | CURRENT | （一个都没有） | CHECK OK: constant 10.00 bp/side = 1.31 pp/yr vs measured grid 3.55 bp/side = 0.47 pp/yr -> CAGR +11.42% vs +12.36% verd |
| etf_book_grid_ladder | `scripts/etf_book_grid_ladder.py` | CURRENT | （一个都没有） | CHECK OK: k1 3.55 bp/side -> CAGR +12.36%; k2 8.65 -> +11.61%; k3 13.75 -> +10.88%; break-even >3 3; verdict=LADDER_ROBU |
| etf_book_headline_phase_band | `scripts/etf_book_headline_phase_band.py` | CURRENT | （一个都没有） | CHECK OK: words, ranks, flags and distributions re-derive from the rows |
| etf_book_held_leg_forward_watch | `scripts/etf_book_held_leg_forward_watch.py` | CURRENT | （一个都没有） | CHECK OK legs=6 pending_only=0 verdict=FORWARD_HOLDS_DROPPED_LEGS_OFTEN_BUT_TOO_FEW_DECISIONS |
| etf_book_hysteresis | `scripts/etf_book_hysteresis.py` | CURRENT | （一个都没有） | hysteresis face OK (cutoff 2026-12-11, grid [0.0, 0.05, 0.1, 0.2, 0.35, 0.5]) |
| etf_book_hysteresis_paths | `scripts/etf_book_hysteresis_paths.py` | CURRENT | （一个都没有） | CHECK OK: 4 arms, 100 cells, family=MIXED_NO_SURVIVOR |
| etf_book_industry_neutral_year_axis | `scripts/etf_book_industry_neutral_year_axis.py` | CURRENT | drift | CHECK OK: cell=N35_R20 rungs=7 verdict=INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE cheapest=None |
| etf_book_k_gap | `scripts/etf_book_k_gap.py` | CURRENT | drift | 规则要 **0.456630**、额度只给 **0.402137**（差 5.45pp）：这张单因此少买 **89 手 + 100 手 + 38 手 + 88 手 + 107 手**，按各自的价折成 **54,520.00 元**。 想先补 |
| etf_book_k_rule_gap_series | `scripts/etf_book_k_rule_gap_series.py` | CURRENT | （一个都没有） | CHECK_OK GAP_IS_CALIBER levels=6 median_run=3.5 switches=1 |
| etf_book_kallow_independent_ruler | `scripts/etf_book_kallow_independent_ruler.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: an input was written after this face — rebuild it |
| etf_book_ladder_benchmark_ruler | `scripts/etf_book_ladder_benchmark_ruler.py` | CURRENT | （一个都没有） | CHECK OK target_rung=6 ceiling=22,944,115 year_word=CONDITIONAL book_top2=0.7611 excess_pool_eq=0.9521 verdict=THE_LADDE |
| etf_book_ladder_r6_entry_ticket | `scripts/etf_book_ladder_r6_entry_ticket.py` | CURRENT | （一个都没有） | CHECK OK rung=6 ceiling=22,944,115 k10_bp=21.6701 verdict=R6_ENTRY_IS_A_MONTH scaling=SUBLINEAR |
| etf_book_ladder_r6_holding_toll | `scripts/etf_book_ladder_r6_holding_toll.py` | CURRENT | （一个都没有） | CHECK OK rung=6 ceiling=22,944,115 k10_delta=-1.63pp ratio=8.5 verdict=K_DEPENDENT elasticity=None |
| etf_book_ladder_ticket_impact | `scripts/etf_book_ladder_ticket_impact.py` | CURRENT | （一个都没有） | CHECK OK rung=1 ceiling=6,470,890 verdict=K_DEPENDENT deltas={'k_5': -0.21, 'k_10': -0.41, 'k_20': -0.81} |
| etf_book_ladder_year_axis | `scripts/etf_book_ladder_year_axis.py` | CURRENT | moved, drift, changed | CHECK OK rungs=7 target_rung=6 year_verdict=CONDITIONAL verdict=THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING |
| etf_book_lag_yearbook | `scripts/etf_book_lag_yearbook.py` | CURRENT | （一个都没有） | CHECK_OK verdict=PENALTY_NOT_UNIFORM spread=-1.07pp range=-3.10..+1.69pp |
| etf_book_leg_attribution | `scripts/etf_book_leg_attribution.py` | CURRENT | （一个都没有） | FACE-OK 2026-12-11 (3 arms, production 8.22pp/yr = plain +9.86 + fill drag -1.63) |
| etf_book_leverage_budget | `scripts/etf_book_leverage_budget.py` | CURRENT | （一个都没有） | check ok: 4 arms, THE_BOOK_ALREADY_RUNS_ABOVE_ITS_TARGET (vol gap -2.43 pp), base 10.42%/SR 1.003 |
| etf_book_liquidity_gate_width | `scripts/etf_book_liquidity_gate_width.py` | CURRENT | （一个都没有） | CHECK_OK GATE_WIDTH_IS_NOT_THE_SOURCE {"cagr_pp": -0.56, "sharpe": -0.061, "worst_year_pp": -2.5253, "oos_cagr": -0.0225 |
| etf_book_live_net_track | `scripts/etf_book_live_net_track.py` | CURRENT | （一个都没有） | OK net(10bp) +0.006% gross -0.018% agree=True |
| etf_book_live_track | `scripts/etf_book_live_track.py` | CURRENT | （一个都没有） | OK 26 rows, 25 transitions, last bar 2026-12-11, cum -0.018% vs bench -1.382% |
| etf_book_live_widths | `scripts/etf_book_phase_atlas_arms.py` | CURRENT | （一个都没有） | live-width face matches its own sources on cutoff 2026-12-11: COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT (paired gap -0.095pp, |
| etf_book_live_widths_pre | `scripts/etf_book_phase_atlas_arms.py` | CURRENT | （一个都没有） | live-width face matches its own sources on cutoff 2026-12-11: COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT (paired gap -0.095pp, |
| etf_book_money_face_witness | `scripts/etf_book_money_face_witness.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: 4 input face(s) written after this one (newest=etf_book_grid_ladder.json) |
| etf_book_month_concentration | `scripts/etf_book_month_concentration.py` | CURRENT | （一个都没有） | CHECK OK verdict=THE_MONEY_IS_SPREAD_OVER_THE_CALENDAR n_whole=82 positive_share=0.597561 top_k_share=0.21211 cagr=0.096 |
| etf_book_nav_envelope | `scripts/etf_book_nav_envelope.py` | CURRENT | （一个都没有） | seed rule: 21 of 2000 rows re-drawn from their index |
| etf_book_no_trade_band | `scripts/etf_book_no_trade_band.py` | CURRENT | moved, drift | CHECK OK arms=6 verdict=NO_TRADE_BAND_DOES_NOT_PAY cutoff=2026-12-11 |
| etf_book_nobond_vt08_curve | `scripts/etf_book_curve_publish.py` | CURRENT | （一个都没有） | CHECK OK: 2 curves re-derived from the published curve alone |
| etf_book_order_capacity_gate | `scripts/etf_book_order_capacity_gate.py` | CURRENT | （一个都没有） | CHECK OK (MATCH) |
| etf_book_phase_atlas_arms | `scripts/etf_book_phase_atlas_arms.py` | CURRENT | （一个都没有） | arms face matches its own sources on cutoff 2026-12-11: buffer_k05=NOT-SEPARABLE / cost05=NOT-SEPARABLE / cost20=REJECT  |
| etf_book_premium_line_class | `scripts/etf_book_premium_line_class.py` | CURRENT | （一个都没有） | { |
| etf_book_promotion_provenance | `scripts/etf_book_promotion_provenance.py` | CURRENT | （一个都没有） | CHECK_OK 7 promoted rows, 6 distinct things, 2 mechanisms, re-derived from results/etf_book_year_gate_vote.json |
| etf_book_quantile_floor | `scripts/etf_book_quantile_floor.py` | CURRENT | （一个都没有） | OK: 8 arms, 52 pairs re-derived from rows; every percentile, interval, permutation p and verdict matches |
| etf_book_rank_ladder_width | `scripts/etf_book_rank_ladder_width.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE", "window": null} |
| etf_book_reader_faces | `scripts/etf_book_reader_faces.py` | CURRENT | （一个都没有） | ok reader faces newer than the width family (card +5518s, sheet +6891s) |
| etf_book_rebal10_capacity | `scripts/etf_book_rebal10_capacity.py` | CURRENT | （一个都没有） | rebal20 plain cagr 16.8900% |
| etf_book_recovery_wait | `scripts/etf_book_recovery_wait.py` | CURRENT | （一个都没有） | check OK  verdict=TYPICALLY_WEEKS_WITH_ONE_LONG_TAIL  n_starts=1682  cutoff=2026-12-11 |
| etf_book_resid_repair | `scripts/etf_book_resid_repair.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "REPAIR_PARTIAL", "window_dd_gain_pp": 4.4349} |
| etf_book_return_attribution | `scripts/etf_book_return_attribution.py` | CURRENT | （一个都没有） | CHECK OK (2026-11-30, verdict=BROAD_BOOK) |
| etf_book_return_regime_identity | `scripts/etf_book_return_regime.py` | CURRENT | （一个都没有） | CHECK OK the identity still reproduces the ticket it names (rebuilt 0.1199 vs published 0.1199 on 2026-12-11) |
| etf_book_rule_null | `scripts/etf_book_rule_null.py` | CURRENT | （一个都没有） | null face matches a re-simulation (seed 20261030, 20000 trials): REJECT_IS_THE_DEFAULT |
| etf_book_seat_mde | `scripts/etf_book_seat_mde.py` | CURRENT | moved, advanced, drift, changed | {"published": "SEAT_TARGET_NOT_REACHED", "recomputed": "SEAT_TARGET_NOT_REACHED", "seats": 30, "checks": {"verdict_reder |
| etf_book_sell_plan | `scripts/etf_book_sell_plan.py` | CURRENT | （一个都没有） | CHECK_OK rungs=5 deepest=235,048 sentence=yes doc=yes |
| etf_book_signed_capital_origin | `scripts/etf_book_signed_capital_origin.py` | CURRENT | （一个都没有） | CHECK OK: signed capital 1,000,000 元, one origin (TICKET-2026-12-11-card.json), 11 declaration sites, 3 printing faces,  |
| etf_book_sleeve_gate | `scripts/etf_book_sleeve_gate.py` | CURRENT | （一个都没有） | check OK (0 problem(s), verdict NO_GATE) |
| etf_book_sleeve_paths | `scripts/etf_book_sleeve_paths.py` | CURRENT | （一个都没有） | check ok: 15 paths, face verdict NO_GATE reproduced from the rows |
| etf_book_split_capacity_alloc | `scripts/etf_book_split_capacity_alloc.py` | CURRENT | （一个都没有） | CHECK OK cells=16 admit=14 verdict=SPLIT_CAPACITY_IS_BOOK_BOUND widest_admit_cap=27124343.0 |
| etf_book_tail_dependence | `scripts/etf_book_tail_dependence.py` | CURRENT | （一个都没有） | check: verdict ROBUST_TO_TAILS (stored ROBUST_TO_TAILS) OK / top share reproduced OK |
| etf_book_thin_day_census | `scripts/etf_book_thin_day_census.py` | CURRENT | （一个都没有） | CHECK OK (MATCH) |
| etf_book_today_capacity | `scripts/etf_book_today_capacity.py` | CURRENT | （一个都没有） | CHECK OK |
| etf_book_universe_birth | `scripts/etf_book_universe_birth.py` | CURRENT | （一个都没有） | CHECK OK arms=4 universe=1550 verdict=NO_NEW_PRODUCT_EFFECT / SPREAD_ACROSS_NAMES existed_gap=0.59pp top3_gap=-0.66pp |
| etf_book_veto_decomposition | `scripts/etf_book_veto_decomposition.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "THE_GAIN_IS_MOSTLY_SELECTION", "total_pp": 4.4349, "selection_leg_pp": 4.4349,  |
| etf_book_veto_window_sweep | `scripts/etf_book_veto_window_sweep.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "MIXED", "n_windows": 24, "fresh_share": 0.4286, "fresh_median_pp": 0.1885, "car |
| etf_book_vol_window_edge | `scripts/etf_book_vol_window_edge.py` | CURRENT | （一个都没有） | vol-window edge: EDGE_AT_FLOOR / best 20d vs shipped 60 / rule ADOPT_WINDOW / paired MIXED_ACROSS_PHASES / 2026-12-11 |
| etf_book_vol_window_phase | `scripts/etf_book_vol_window_phase.py` | CURRENT | （一个都没有） | vol-window phases: ADOPT_WINDOW / best 30d 4/4 phases / paired MIXED_ACROSS_PHASES / identity PASS / 2026-12-11 |
| etf_book_voltarget_dial | `scripts/etf_book_voltarget_dial.py` | CURRENT | moved, drift | check OK: verdict=EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL joint=3/3 vt08_bind=0.845238 vt12_bind=0.440476 |
| etf_book_voltarget_lag | `scripts/etf_book_voltarget_lag.py` | CURRENT | （一个都没有） | disclosure: face priced at 2026-10-28, production card at 2026-12-11 (re-derived each round) |
| etf_book_voltarget_phase | `scripts/etf_book_voltarget_phase.py` | CURRENT | drift, changed | voltarget_phase --check OK {'cells': 16, 'share_up': 1.0, 'median_pp': 1.5, 'noise_pp': 1.81} -> within noise: the arm w |
| etf_book_voltarget_tail | `scripts/etf_book_nav_envelope.py` | CURRENT | （一个都没有） | OK: 5 paired block arms re-judged against their rows |
| etf_book_width_fit | `scripts/etf_book_width_fit.py` | CURRENT | （一个都没有） | CHECK_OK width 5 IS the ticket's live row on bar 2026-12-09 (0.4046%) and every row re-derives |
| etf_book_width_floor | `scripts/etf_book_phase_atlas_arms.py` | CURRENT | （一个都没有） | width face matches its own sources on cutoff 2026-12-11: DIRECTION_NOT_A_SIZE (width required 127.02) |
| etf_book_width_gate_headroom | `scripts/etf_book_width_gate_headroom.py` | CURRENT | drift | CHECK OK: CASH_LEG_IS_TOO_EXPENSIVE / w_star 0.325 / cagr 0.052 / cutoff 2026-12-09 |
| etf_book_width_neighbors | `scripts/etf_book_width_neighbors.py` | CURRENT | behind | CHECK_OK SIX_NAMES_SURVIVES_EVERY_CLOCK across clocks 10/20/40 |
| etf_book_width_return | `scripts/etf_book_width_return.py` | CURRENT | （一个都没有） | CHECK_OK both roads re-derive from the printed rows (BOTH_CHEAP, gap 1.4400 pp) |
| etf_book_width_vol_tradeoff | `scripts/etf_book_width_vol_tradeoff.py` | CURRENT | drift | check OK verdict=VOL_TARGET_FIXES_RISK_BUT_COSTS_RETURN arms=4 cutoff=2026-12-04 |
| etf_book_window_label | `scripts/etf_book_window_label.py` | CURRENT | （一个都没有） | check OK: ROW_LABELED_BY_WINDOW / gap +4.44 pp/yr / full 7.55% / 2020-2023 3.9 / 2024+ 11.99% / 2026-12-11 |
| etf_book_year_boundary | `scripts/etf_book_year_boundary.py` | CURRENT | （一个都没有） | CHECK OK verdict=THE_LINE_READS_THE_CALENDAR fail_n=2/12 span=2020-01-03..2026-12-11 calendar=0.7084 line=0.70 |
| etf_book_year_gate_benchmark_ruler | `scripts/etf_book_year_gate_benchmark_ruler.py` | CURRENT | （一个都没有） | CHECK OK cell=N35_R20 book_top2=0.7952 pool_eq_abs=1.6837 pool_eq_excess=0.6504 verdict=Y4_IS_THE_MARKET_TABLE |
| etf_book_year_gate_nfree_ruler | `scripts/etf_book_year_gate_nfree_ruler.py` | CURRENT | （一个都没有） | CHECK OK verdict=TOP_HALF_RULER_CUTS_BUT_KEEPS_FLIP books=3 cells=270 cutoff=2026-12-04 |
| etf_factor_family_scan | `scripts/etf_factor_family_scan.py` | CURRENT | （一个都没有） | CHECK_OK SIX_FACES_IS_FINAL {"path": {"cagr_pp": -0.85, "sharpe": -0.085, "worst_year_pp": -1.3378, "oos_cagr": -0.028}, |
| etf_nav_source_dating | `scripts/etf_nav_source_dating.py` | CURRENT | （一个都没有） | CHECK_OK rows=202 decidable=85 board_same=74 board_prev=4 sina_prev=4 gap_set_rows=35 ticket_legs=5 ticket_dated=1 |
| etf_nobond_ticket | `scripts/etf_book_nobond_ticket.py` | CURRENT | （一个都没有） | check ok: 5 picks, scale 0.7551, 3 tickets, verdict TRADABLE_AT_1M |
| etf_sign_prior | `scripts/etf_sign_prior.py` | CURRENT | （一个都没有） | verdict=peeking_loses_to_the_textbook stored=peeking_loses_to_the_textbook all_ok=True reasons=none |
| etf_spread_calibration | `scripts/etf_spread_calibration.py` | CURRENT | （一个都没有） | CHECK OK: shrink=0.3992 cost 9.43 bp (floor 6.05 / ceiling 13.39) net -0.40 pp verdict=CLOSE_LINE (panel 2026-12-11 == f |
| etf_top200_grid_rule | `scripts/etf_top200_grid_rule.py` | CURRENT | （一个都没有） | CHECK OK: one step 8.83 bp (median 7.95) floor 10.83 bp vs gross -8.03 bp -> net -1.46 pp verdict=CLOSE_LINE_NO_REACHABL |
| etf_top200_overnight_cell | `scripts/etf_top200_overnight_cell.py` | CURRENT | （一个都没有） | check ok: NO_EDGE, Thu -8.66 bp t=-2.762 p=0.011, 7/7 negative years (panel 2026-12-11 == face 2026-12-11) |
| etf_top200_overnight_cost_leg | `scripts/etf_top200_overnight_cost_leg.py` | CURRENT | （一个都没有） | check ok: INDETERMINATE, Thu -8.66 bp t=-2.762 p=0.011, cost 20.61 bp, net -6.22 pp/yr, 7/7 negative years (panel 2026-1 |
| etf_top200_tick_floor | `scripts/etf_top200_tick_floor.py` | CURRENT | （一个都没有） | CHECK OK: one tick 8.83 bp (median 7.95) floor 10.83 bp vs gross -8.03 bp -> net -1.46 pp verdict=OPEN_IN_BUCKET (panel  |
| etf_weekday_overnight | `scripts/etf_weekday_overnight.py` | CURRENT | （一个都没有） | check ok: NO_EDGE, worst Thu net 0.45 pp, t=-0.89, 6/7 negative years (panel 2026-12-11 == face 2026-12-11) |
| face_input_pin_census | `scripts/face_input_pin_census.py` | UNPROBED_TIMEOUT | （一个都没有） | TIMEOUT after 120s (attempt 1 of 4) |
| face_orphan_census | `scripts/face_orphan_census.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE published face disagrees with the worktree: counts, soft_orphans, rows |
| floor_ledger | `scripts/etf_book_floor_ledger.py` | CURRENT | （一个都没有） | CHECK_OK floor=0.402137 verdict=REAPPLY_REQUIRED rows=14 |
| futures_sleeve_economics | `scripts/futures_sleeve_economics.py` | CURRENT | （一个都没有） | [check] FRESH face=panel=2026-12-11 |
| harvest_census | `scripts/etf_swap_harvest_census.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | CHECK FAIL problems=['STALE: face bar 2026-12-10 is behind the settled lane bar 2026-12-11 (1718 of 1724 files agree on  |
| holder_patience | `scripts/etf_book_holder_patience.py` | CURRENT | （一个都没有） | CHECK OK: control reproduced on 2026-12-11, 20 rules x 2 calibers, verdict EVERY_RULE_IN_THE_GRID_COSTS, page==face |
| holder_patience_pre2020 | `scripts/etf_book_holder_patience_pre2020.py` | CURRENT | （一个都没有） | OK: two windows, controls reproduced, page block matches (etf_book_holder_patience_pre2020) |
| idx_fut_carry_always_on_price | `scripts/idx_fut_carry_always_on_price.py` | CURRENT | （一个都没有） | CHECK_OK idx_fut_carry_always_on_price (2 products, verdict PAYS_ON_ITS_WORST_RULER_BUT_THE_RATE_IS_RULER_BOUND) |
| idx_fut_carry_capacity_lots | `scripts/idx_fut_carry_capacity_lots.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: input face(s) moved: spec_face -- rebuild this face |
| idx_fut_carry_decision_face | `scripts/idx_fut_carry_decision_face.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: input face(s) moved: open_capital -- rebuild this face |
| idx_fut_carry_rebudget_floor | `scripts/idx_fut_carry_rebudget_floor.py` | CURRENT | （一个都没有） | CHECK_OK idx_fut_carry_rebudget_floor (verdict FLOOR_ABOVE_CAPACITY, rung 1/1) |
| idx_fut_carry_rent_by_component | `scripts/idx_fut_carry_rent_by_component.py` | CURRENT | （一个都没有） | CHECK_OK rungs=2 engine=1/1 band=0/1 rent=MIXED_RENT rebudget=REBUDGETING_WOULD_HELP |
| idx_fut_carry_roll_step_reversal | `scripts/idx_fut_carry_roll_step_reversal.py` | CURRENT | （一个都没有） | CHECK_OK verdict=MIXED_BY_PRODUCT cutoff=2026-12-11 |
| idx_fut_proxy_noise | `scripts/idx_fut_proxy_noise.py` | CURRENT | （一个都没有） | proxy noise vs the published rule (pre-registered lines: 10.0 bp/day, 95% agreement) |
| idx_fut_roll_tenor | `scripts/idx_fut_roll_tenor.py` | CURRENT | （一个都没有） | check: face re-derives exactly (4 products, cutoff=2026-11-20) |
| idx_fut_sawtooth_basis_attribution | `scripts/idx_fut_sawtooth_basis_attribution.py` | CURRENT | （一个都没有） | CHECK OK: 1 pair(s) re-derived, face matches |
| idx_fut_sawtooth_orderable | `scripts/idx_fut_sawtooth_orderable.py` | CURRENT | （一个都没有） | OK cutoff=2026-12-11 verdict=NOT_ORDERABLE_AFTER_TOLL bars=2385 |
| import_git_coverage | `scripts/import_git_coverage.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE results\import_git_coverage.json moved since the face was written (scanned set, ref HEAD, ref origin/main) |
| industry_neutral_reversal_panel | `scripts/stock_industry_neutral_reversal.py` | UNPROBED_TIMEOUT | （一个都没有） | TIMEOUT after 120s (attempt 1 of 4) |
| k_grid | `scripts/etf_book_k_grid.py` | CURRENT | （一个都没有） | [check] OK verdict=GRID_COSTS delta=-0.27pp spread=0.46pp / decision phase 0, overlay phase 7 / ledger 37/37 off-grid |
| label_census | `scripts/etf_label_census.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "labels_multi": 70, "groups": 68, "shared_pairs_crosschecked": 1, "pairs_rederived": 387, " |
| late_sheet_price | `scripts/etf_book_late_sheet_price.py` | CURRENT | （一个都没有） | PASS nobond_vt08: control replays the engine |
| limitup_broken_board_t1_legal | `scripts/limitup_broken_board_t1_legal.py` | CURRENT | （一个都没有） | PAGE OK |
| limitup_broken_board_w2_sellability | `scripts/limitup_broken_board_w2_sellability.py` | CURRENT | （一个都没有） | CHECK OK: 3067 bytes of readings match the re-derivation |
| limitup_broken_board_w2_tradable | `scripts/limitup_broken_board_w2_tradable.py` | CURRENT | （一个都没有） | CHECK OK: 2310 bytes of readings match the re-derivation |
| limitup_gapdown_t1_rule | `scripts/limitup_gapdown_t1_rule.py` | CURRENT | （一个都没有） | CHECK_OK limitup_gapdown_t1_rule: False |
| liquidity_era_write | `scripts/etf_book_liquidity_era.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "notes": [], "verdict": "NOT_SEPARABLE_IN_THIS_ERA"} |
| liquidity_select_write | `scripts/etf_book_liquidity_select.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "SUBSTITUTION_NOT_SEPARABLE"} |
| live5_capacity_quantiles | `scripts/etf_book_live5_capacity_quantiles.py` | CURRENT | （一个都没有） | check OK: verdict=PRINTED_CAPACITY_IS_A_MEDIAN_DAY_READING printed=5,704,149 every_day=147,221 nine_in_ten=4,372,922 sha |
| live_book_day_words | `scripts/live_book_day_words.py` | CURRENT | （一个都没有） | STALE the published face describes page 2026-12-11 while the page is 2026-12-12; re-run to republish |
| live_book_section_bars | `scripts/live_book_section_bars.py` | CURRENT | （一个都没有） | [check] CHECK_OK verdict=PAGE_MIXES_BARS headline=2026-12-11 off=5 unknown=4 |
| live_usage_day_words | `scripts/live_usage_day_words.py` | CURRENT | （一个都没有） | verdict PRINTED_DATES_AGREE / page 2026-12-13 / bar 2026-12-11 / printed 17 lines (self-dated 12 / undated 0) |
| minute_feed_first_reader | `scripts/minute_feed_first_reader.py` | CURRENT | （一个都没有） | CHECK OK: face matches the feed on disk (cutoff 2026-12-10) |
| moneyflow_dc_forward | `scripts/update_moneyflow_dc.py` | CURRENT | （一个都没有） | OK moneyflow_dc panel cutoff 2026-12-11 covers complete-bar 2026-12-11 (5213 files) |
| moneyflow_egress_truth | `scripts/moneyflow_egress_truth.py` | CURRENT | （一个都没有） | check OK: verdict=EGRESS_LEVEL_BLOCK alive=- digest_holds=False (6 cells) / matrix is 3.8h old (< 12h) and the panel is  |
| next_decision | `scripts/etf_book_next_decision.py` | CURRENT | （一个都没有） | CHECK_OK verdict=UNKNOWN next=None claims=3 off_grid=0 |
| paired_book_ticket | `scripts/paired_book_ticket.py` | CURRENT | （一个都没有） | CHECK OK: 7 wallets on bar 2026-12-11, first full hold at 95,480 CNY |
| panel_consumer_staleness | `scripts/panel_consumer_staleness.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE: 2 consumer script(s) changed after this census: scripts/etf_book_capacity_at_question.py, scripts/etf_book_delive |
| permission_persistence | `scripts/etf_book_permission_persistence.py` | CURRENT | （一个都没有） | [check] CHECK_OK (6 leg(s) checked) |
| phase_admission_write | `scripts/etf_book_phase_admission.py` | CURRENT | （一个都没有） | {"ok": true, "state": "REFUSED_AT_SOME_PHASE", "phases": 5, "evidence_cutoff": "2026-12-11"} |
| phase_first_year | `scripts/etf_book_phase_first_year.py` | CURRENT | （一个都没有） | nobond_vt08_adopted      2020-01-01 top2 pub 0.7084 ann 0.7054 drop 0.7777 |
| phase_gate_write | `scripts/candidate_year_gate_phases.py` | CURRENT | （一个都没有） | PASS phase face and yearly gate are both on 2026-12-11 |
| positions_ledger | `scripts/etf_book_positions.py` | CURRENT | （一个都没有） | CHECK_OK: PRINTED_ROWS_REBUILD_THE_BOOK (results/etf_book_positions.json, 0 gap row(s), ledger 26 bar(s)) |
| premium_phases | `scripts/etf_book_premium_phases.py` | CURRENT | （一个都没有） | premium_phases --check OK {'phases': 4, 'positive_phases': 4, 'median_pp': 6.6} -> level: the premium is positive on 4/4 |
| rebalance_convention_bias | `scripts/etf_book_rebalance_convention_bias.py` | CURRENT | （一个都没有） | check OK: verdict=PUBLISHED_IS_OPTIMISTIC_BY_THE_REBALANCE_BONUS bias_pp=0.1600 years_positive=6/7 replay_gap=1.11e-15 |
| rebalance_cost_price | `scripts/etf_book_rebalance_cost_price.py` | CURRENT | （一个都没有） | check OK: verdict=PUBLISHED_STILL_OPTIMISTIC_AFTER_COSTS gap_pp=0.1600 anchor_penalty_pp=-0.0900 drag(pub/real/daily)=1. |
| rebalance_day_funding | `scripts/rebalance_day_funding.py` | CURRENT | （一个都没有） | OK rebalance_day_funding: 83 periods, gap +0.94pp, verdict UNDERPOWERED_GAP_BELOW_LINE, cutoff 2026-10-15 |
| regime_cap_binding_days | `scripts/regime_cap_binding_days.py` | CURRENT | （一个都没有） | CHECK OK: 49 sessions, 12 bear, 26 RED -- all derivation keys agree |
| regime_cap_breach_cash_vs_repo | `scripts/regime_cap_breach_cash_vs_repo.py` | CURRENT | （一个都没有） | {"rc": 0, "problems": []} |
| regime_cap_breach_pnl | `scripts/regime_cap_breach_pnl.py` | CURRENT | （一个都没有） | {"rc": 0, "problems": []} |
| regime_cap_breach_timeline | `scripts/regime_cap_breach_timeline.py` | CURRENT | （一个都没有） | check ok (verdict=CAP_MET_ONCE_THEN_RELEVERAGED binding=26 episodes=5 total_excess=1,199,173) |
| regime_cap_compliance_cost | `scripts/regime_cap_compliance_cost.py` | CURRENT | （一个都没有） | check ok: 3 account(s) re-priced against 2026-12-11, every printed number matches |
| regime_cap_enforced_counterfactual | `scripts/regime_cap_enforced_counterfactual.py` | CURRENT | （一个都没有） | CHECK OK / ENFORCING_THE_CAP_WOULD_HAVE_COST_5249_32_CNY / digest dc25ba917f3633d1 |
| regime_cap_measure_sizes | `scripts/regime_cap_measure_sizes.py` | CURRENT | （一个都没有） | check ok (verdict=PAGE_SAYS_EQUITY_EXPOSURE_RULE_SAYS_TOTAL total=1,199,173 equity=71,612 gap=1,127,561) |
| repo_quote_arrival | `scripts/repo_quote_arrival.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | [repo_quote_arrival] STALE -- page_vs_frontier differ from the file on disk |
| scale_floor | `scripts/etf_book_scale_floor.py` | CURRENT | （一个都没有） | CHECK_OK floor=0 verdict=CAPACITY_LIMITED top2=0.7084 (year gate 0.7084) arms=7 |
| section_artifact_age | `scripts/section_artifact_age.py` | CURRENT | （一个都没有） | CHECK OK n_off_headline=5 by_reason={'no_writer_named': 2, 'writer_has_not_run': 3} |
| sibling_entry | `scripts/etf_book_sibling_entry.py` | CURRENT | moved | [sibling_entry] CHECK_OK the ticket already buys the cheapest live ticker of every index it holds: no swap saves anythin |
| sibling_gap | `scripts/etf_book_sibling_gap.py` | CURRENT | （一个都没有） | [sibling_gap] CHECK_OK no pair carries a gap that can be read: 1 pair(s) unverifiable or immaterial |
| sign_flip_phase | `scripts/etf_sign_flip_phase_test.py` | CURRENT | （一个都没有） | OK results/etf_sign_flip_phase_test.json verdict=PHASE_FRAGILE cells=40 median=+1.25pp |
| smoke_negcontrol_vacuity | `scripts/smoke_negcontrol_vacuity.py` | CURRENT | （一个都没有） | {"verdict": "PUBLISHED_CONTROLS_SPEAK", "silent_published_controls": [], "page_generation": "2026-12-12T22:17:19+08:00", |
| smoke_red_recheck | `scripts/smoke_red_recheck.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE smoke roster moved (2026-12-12T20:41:03 -> 2026-12-13T14:09:13): re-ask the red legs |
| start_grid_write | `scripts/etf_book_start_grid.py` | CURRENT | （一个都没有） | {"ok": true, "state": "REFUSED_AT_SOME_PHASE", "starts": 25, "evidence_cutoff": "2026-12-11"} |
| swap_convergence | `scripts/etf_book_swap_convergence.py` | CURRENT | behind, moved, changed | CHECK_OK measured=0 |
| swap_effect | `scripts/etf_book_swap_effect.py` | CURRENT | drift | CHECK_OK rows=0 level=None path=None combined=None |
| swap_freshness | `scripts/etf_book_swap_freshness.py` | CURRENT | （一个都没有） | sibling_entry     2026-12-11  lag=0    FRESH        on the 2026-12-11 close |
| swap_stack | `scripts/etf_book_swap_stack.py` | CURRENT | （一个都没有） | CHECK_OK: NOTHING_TO_NET (results/etf_book_swap_stack.json, 0 action(s)) |
| swap_toll | `scripts/etf_book_swap_toll.py` | CURRENT | （一个都没有） | CHECK_OK rows=0 |
| swap_track | `scripts/etf_book_swap_track.py` | CURRENT | （一个都没有） | CHECK_OK rows=0 drift=None merge_sigma=None |
| swap_trigger | `scripts/etf_book_swap_trigger.py` | CURRENT | （一个都没有） | CHECK_OK: 1 pair(s), threshold 0.16 pp = one exchange (2 sides); manoeuvre 0.32 pp (4 sides) is published, not the thres |
| swap_units | `scripts/etf_book_swap_units.py` | CURRENT | drift | CHECK_OK rows=0 shares=None lots=None realised=None |
| target_price_write | `scripts/etf_book_target_price.py` | CURRENT | （一个都没有） | [check] 5 target row(s) re-derived, 0 mismatch |
| three_book_size_tape | `scripts/three_book_size_tape.py` | CURRENT | （一个都没有） | CHECK OK: ROLLING_RULER_ADDS_LEVERAGE_IN_STRESS today=0.4981/0.4442 cagr_gap=+1.52pp stress_lev_gap=+0.1904 |
| three_book_size_units | `scripts/three_book_size_units.py` | CURRENT | （一个都没有） | CHECK OK: THE_UNIT_SLIP_IS_A_LEVERAGE_SLIP carry 131 -> 789,969 (6047x) lots=0 perf -0.05pp/-0.0052 lev +0.79 |
| three_book_wallet | `scripts/three_book_wallet.py` | CURRENT | （一个都没有） | OK three_book_wallet: 1681 bars to 2026-12-11, best inside gate Sharpe 1.114 |
| three_book_wallet_holdout | `scripts/three_book_wallet_holdout.py` | CURRENT | （一个都没有） | OK three_book_wallet_holdout: 1181 bars, 5 refits, REFITTING_HURTS |
| three_book_wallet_ladder | `scripts/three_book_wallet_ladder.py` | CURRENT | （一个都没有） | OK three_book_wallet_ladder: 15 rungs to 2026-12-11, first lot at 1,137,862 CNY, gate closes at 2,275,725 |
| three_book_wallet_ride | `scripts/three_book_wallet_ride.py` | CURRENT | （一个都没有） | check: OK -- no upstream drift; wallet arm reproduces the parent's published best_inside_gate; verdict A_YEAR_IS_A_RANGE |
| three_book_wallet_target_knob | `scripts/three_book_wallet_target_knob.py` | CURRENT | （一个都没有） | check ok: 6 arms, THE_KNOB_CROSSED_A_FLOOR_AND_JUMPED, 8% best 0.0685/1.114 |
| ticket_band | `scripts/etf_book_ticket_band.py` | CURRENT | （一个都没有） | {"ok": true, "problems": [], "verdict": "BOTH_LINES_HOLD_AT_SIGNED", "moved_inputs": ["the ticket results/etf_book_order |
| ticket_floor_write | `scripts/etf_book_ticket_floor.py` | CURRENT | （一个都没有） | {"ok": true, "verdict": "TRADABLE_AT_1000000", "capital_cny": 1000000, "problems": []} |
| toll_scope | `scripts/etf_book_toll_scope.py` | CURRENT | moved, drift, changed | CHECK_OK |
| treasury_curve_page | `scripts/treasury_curve_page.py` | CURRENT | （一个都没有） | CHECK_OK block matches face (871 chars, line endings normalised) |
| trial_labor_direction_audit | `scripts/trial_labor_direction_audit.py` | CURRENT | drift | CHECK OK: DIRECTION_BLIND_MEMBERS_NAMED / faces 5 / admitted 2 / negative 2 |
| update_cb_dual_low | `scripts/cb_dual_low.py` | CURRENT | （一个都没有） | check OK: published bar == expected 2026-12-11, panel stamp 25300918B/2026-12-12T03:03:42 |
| vol_target_gate | `scripts/etf_book_vol_target_gate.py` | CURRENT | （一个都没有） | check OK |
| work_bank_supply_truth | `scripts/work_bank_supply_truth.py` | WORD_APPEARS_AT_RUNTIME | （一个都没有） | STALE supply face differs from a fresh build (bank or queue moved): off_bank |
| wrapper_year_gate | `scripts/etf_book_wrapper_year_gate.py` | CURRENT | （一个都没有） | PASS three arms published (got 3) |
| year_caliber | `scripts/etf_book_year_caliber.py` | CURRENT | （一个都没有） | check PASS: primary=effective_years composite=FAIL |
| year_concentration_money | `scripts/etf_book_year_concentration_money.py` | CURRENT | （一个都没有） | CHECK OK: 3 books re-derived, line 70.00%, capital 1,000,000 |
| year_gate_write | `scripts/etf_book_year_gate.py` | CURRENT | （一个都没有） | PASS three books published (got 3) |

## 这张面不回答什么

- 它不判这些面算得对不对：`CURRENT` 只说明此刻是绿的，`PERMANENT_RED` 只说明它红了且没有写者会被买。

- 源码里出现 STALE 不等于运行时一定会印（词可能在另一条分支上），反向也只对本次运行成立——所以 live 列带着每条腿脚本的摘要，脚本一改这张面的 live 列就 STALE。

- 只查 `s6_chain_bmc.py` 的 LEGS 表；冒烟腿与人工跑的面不在射程。

复现：`python scripts\chain_contract_word_audit.py run`（只跑候选腿，约 742.9s）；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。

