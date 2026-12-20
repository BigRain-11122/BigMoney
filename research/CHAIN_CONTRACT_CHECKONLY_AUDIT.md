# 没有写者的那一半链腿

> 生成 2026-12-20T19:53:15+0800 ｜ 链 `Tools\s6_chain_bmc.py` ｜ 581 腿 / 319 条带写者 / **262 条只有检查**

## 一句话

r2841 只量了带写者的 317 条腿：写者只在探针印出 **STALE** 时才被买（r1934/r1850）。剩下 262 条腿**没有写者**——它们红了就没有任何人能被买，面会一直红到有人手动重生。这张面第一次给这半条链定价。

读数：**262 条只有检查的腿里，3 条今天红着**（STALE_UNPAYABLE 0 ／ SOURCE_BLOCKED 1 ／ SILENT_FREEZE 0 ／ DEFECT_RED 0 ／ UNEXPLAINED_RED 2），1 条未探到。判词 **INCOMPLETE_SWEEP**。

## 逐腿

| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |
|---|---|---|---|---|
| lane_source_truth | `scripts/lane_source_truth.py` | SOURCE_BLOCKED | behind | astock_daily   PASS                   panel_tail=2026-12-18 expected=2026-12-18 files=40/5221 log_fail=0/0 |
| update_daily | `scripts/update_daily.py` | UNEXPLAINED_RED | behind, drift, changed | === Bigmoney daily update 2026-12-20 19:38:15 === |
| update_futures_contracts | `scripts/update_futures_contracts.py` | UNEXPLAINED_RED | advanced | {"verdict": "SOURCE_UNAVAILABLE", "panel_max_before": "2026-12-18", "panel_max_after": "2026-12-18", "live": ["IC2612",  |
| admission_eta | `scripts/etf_book_admission_eta.py` | - | drift, changed | - |
| admission_eta_write | `scripts/etf_book_admission_eta.py` | - | drift, changed | - |
| admit_cost_ladder | `scripts/etf_book_admit_cost_ladder.py` | - | behind, moved, drift, changed | - |
| admit_cost_ladder_write | `scripts/etf_book_admit_cost_ladder.py` | - | behind, moved, drift, changed | - |
| aggr_paper | `scripts/aggressive_lab.py` | - | drift, changed | - |
| ah_panel | `scripts/ah_panel_puller.py` | - | behind, moved, drift | - |
| alloc_paper | `scripts/alloc_paper.py` | - | drift, changed | - |
| b_layer | `-` | - | （一个都没有） | - |
| beta_paths | `scripts/etf_book_beta_paths.py` | - | behind, moved, drift | - |
| beta_paths_write | `scripts/etf_book_beta_paths.py` | - | behind, moved, drift | - |
| build_status | `-` | - | （一个都没有） | - |
| cal_audit | `scripts/exchange_calendar_audit.py` | CURRENT | behind, moved, changed | data_lag_audit: in_sync / calendar 1990-12-19..2026-12-31 (8797d) / expected 2026-12-18 / active 1719/1725 syms effectiv |
| calendar_distance | `scripts/etf_book_calendar_distance.py` | - | drift, changed | - |
| capacity_at_size | `scripts/etf_book_capacity_at_size.py` | - | changed | - |
| capacity_at_size_write | `scripts/etf_book_capacity_at_size.py` | - | changed | - |
| capital_placement | `scripts/capital_placement.py` | - | （一个都没有） | - |
| card_ledger_guard | `Tools/card_ledger_guard.py` | - | （一个都没有） | - |
| cash_vehicle | `scripts/etf_book_cash_vehicle.py` | - | moved | - |
| cash_vehicle_write | `scripts/etf_book_cash_vehicle.py` | - | moved | - |
| ceo_live_usage | `scripts/ceo_live_usage.py` | - | behind, moved, drift, changed | - |
| chain_writer_audit | `Tools/chain_writer_audit.py` | CURRENT | behind, moved | verdict                                        CHECK_WITHOUT_WRITER |
| chain_writer_audit_check | `Tools/chain_writer_audit.py` | CURRENT | behind, moved | check: 8 faces checked, 8 known check-only, 0 newly paired |
| compute_audit | `scripts/compute_audit.py` | CURRENT | drift, changed | {"ts": "2026-12-20 19:11:41", "machine": "bm-c", "audit_version": "v2.4.3", "cpu_total_pct": 22.0, "py_cpu_pct": 0.3, "c |
| concentration_levers | `scripts/etf_book_concentration_levers.py` | - | behind, moved, drift, changed | - |
| concentration_levers_write | `scripts/etf_book_concentration_levers.py` | - | behind, moved, drift, changed | - |
| count_only_claims | `scripts/count_only_claims.py` | CURRENT | （一个都没有） | {"host": "bm-c", "verdict_counts": {"NAMES_PARTIAL": 2, "COUNT_DISAGREES": 1, "COUNT_CHECKED_LOCAL": 1, "COUNT_CHECKED_T |
| cut_gate_pass | `scripts/etf_book_cut_gate_pass.py` | - | moved | - |
| cut_gate_pass_write | `scripts/etf_book_cut_gate_pass.py` | - | moved | - |
| cut_order_gap | `scripts/etf_book_cut_order_gap.py` | - | behind, moved, drift, changed | - |
| cut_order_gap_write | `scripts/etf_book_cut_order_gap.py` | - | behind, moved, drift, changed | - |
| daily_report | `scripts/daily_report.py` | - | behind, drift, changed | - |
| data_lane_freshness | `scripts/data_lane_freshness.py` | CURRENT | behind, moved, advanced, drift, changed | retired  options        tail=2026-09-30 missing=52 |
| data_lane_freshness_close | `scripts/data_lane_freshness.py` | - | behind, moved, advanced, drift, changed | - |
| data_lane_tail_certification | `scripts/data_lane_freshness.py` | CURRENT | behind, moved, advanced, drift, changed | certified  futures        full=2026-12-18  sample=2026-12-18  files=10/10 holders=10 laggards=0 (carried, scanned 2026-1 |
| decision_line | `scripts/etf_book_decision_line.py` | - | moved, drift, changed | - |
| decision_line_write | `scripts/etf_book_decision_line.py` | - | moved, drift, changed | - |
| derisk_rule | `scripts/etf_book_derisk_rule.py` | - | moved | - |
| derisk_rule_write | `scripts/etf_book_derisk_rule.py` | - | moved | - |
| divlowvol_live_track | `scripts/divlowvol_live_track.py` | CURRENT | moved, drift, changed | {"face": "DIVLOWVOL-LIVE-TRACK", "list_as_of": "2026-12-02", "entry_bar": "2026-12-03", "cutoff": "2026-12-18", "window_ |
| divlowvol_live_track_check | `scripts/divlowvol_live_track.py` | CURRENT | moved, drift, changed | CHECK_OK DIVLOWVOL-LIVE-TRACK window 2026-12-03..2026-12-18 n=20 ret=+3.50% net=+3.41% (cost ROTATION 9.38bp) bench=-1.3 |
| dualrun | `scripts/pool_dualrun_reconcile.py` | CURRENT | drift | [pool_dualrun] ZERO-DRIFT (merged view == shared blob, 751 entries, drift-free streak 51, cutoff 2026-12-11T10:45:00+08: |
| e33_ladder_census | `scripts/e33_ladder_census.py` | - | moved | - |
| etf_book_base_basis_audit | `scripts/etf_book_base_basis_audit.py` | CURRENT | drift | lane guard: docs/live_book is bm-a's face; this machine (bm-c) stdout-only, zero writes |
| etf_book_bets_face | `scripts/etf_book_bets_face.py` | CURRENT | （一个都没有） | { |
| etf_book_block_write | `scripts/etf_book_nav_envelope.py` | CURRENT | behind, moved, advanced, drift, changed | block length 1/5/10/20/40/60/120/250: the headline's LOCATION is stable (point pctile 47.6 to 51.6, CAGR p50 9.32 to 9.7 |
| etf_book_capacity_floor_gap | `scripts/etf_book_capacity_floor_gap.py` | - | moved, drift | - |
| etf_book_capacity_rule | `scripts/etf_book_capacity_rule.py` | - | （一个都没有） | - |
| etf_book_card_track | `scripts/etf_book_card_track.py` | CURRENT | moved, drift | CARD-TRACK 2026-12-18 card=12 ledger=12 agreement=AGREE / weights maxdiff=3.2e-05 scale=0.8428/0.8428 cash=0.1572/0.1572 |
| etf_book_cash_caliber_band | `scripts/etf_book_cash_caliber_band.py` | CURRENT | moved, drift | repo bars 2020-01-03..2026-12-18 n=1687 |
| etf_book_causal_headline | `scripts/etf_book_causal_headline.py` | CURRENT | moved, drift | causal headline: TABLE_PRINTS_BOTH_ARMS / printed 9.5% vs declared 8.18% vs as-coded 9.49% / cutoff 2026-12-18 / 45.6s |
| etf_book_causal_rebuild | `scripts/etf_book_causal_rebuild.py` | CURRENT | behind, drift, changed | no-op: face already priced on panel bar 2026-12-18 by this script (r4bf135a2f55edbc4) |
| etf_book_ceo_page | `scripts/etf_book_ceo_page.py` | - | behind, moved, advanced, drift, changed | - |
| etf_book_concentration | `scripts/etf_book_concentration.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-18 by this script (r4d7b8e56b4fd6d52) |
| etf_book_day_delta_write | `scripts/etf_book_day_delta.py` | - | behind, moved, advanced, changed | - |
| etf_book_entry_gate | `scripts/etf_book_entry_gate.py` | CURRENT | behind, moved, drift | no-op: face already priced on panel bar 2026-12-18 by this script (r75189b7fb9360e36) |
| etf_book_entry_lag | `scripts/etf_book_entry_lag.py` | - | （一个都没有） | - |
| etf_book_exec_delta | `scripts/etf_book_exec_delta.py` | CURRENT | behind, moved, drift, changed | 账上 4 只（**2026-11-10 那本**，不是今天的账） → 票面 5 只：从 2026-11-10 到 2026-12-18 要 卖 **392,404.90 元**、买 **401,749.00 元**，合计动 **794,15 |
| etf_book_exec_delta_check | `scripts/etf_book_exec_delta.py` | CURRENT | behind, moved, drift, changed | CHECK_OK rows=9 turnover=794153.90 verdict=SHEET_IMPLIES_A_SWAP |
| etf_book_exit_liquidity | `scripts/etf_book_exit_liquidity.py` | CURRENT | behind, drift | panel (5305, 1563) first=2005-02-23 last=2026-12-18 flips=169  36.8s |
| etf_book_flip_contamination | `scripts/etf_book_flip_contamination.py` | CURRENT | moved, changed | wrote results\etf_book_flip_contamination.json (verdict MATERIAL) |
| etf_book_forced_hold | `scripts/etf_book_forced_hold.py` | CURRENT | behind, moved, advanced, drift | panel (5305, 1563) first=2005-02-23 last=2026-12-18 flips=169  36.5s |
| etf_book_forward | `scripts/etf_book_forward.py` | CURRENT | behind, moved, drift, changed | ledger history: 23 of 41 published bar(s) restated after publication / 2026-10-29 1.0145364760 -> 1.0145314121 (factor 0 |
| etf_book_idle_cash | `scripts/etf_book_idle_cash.py` | CURRENT | moved, drift, changed | bond-free universe 1563, flips repaired 169 |
| etf_book_ih_hedge | `scripts/etf_book_ih_hedge.py` | CURRENT | （一个都没有） | beta=0.0747 corr=0.142 removable=2.0% -> UNEXECUTABLE_AT_THIS_SIZE |
| etf_book_ih_tail_ci | `scripts/etf_book_ih_tail_ci.py` | CURRENT | （一个都没有） | tail TAIL_BETA_IS_REAL / hedge HEDGE_NOT_MEASURABLE / dsharpe -0.023 [-0.101, 0.068] |
| etf_book_live_quote | `scripts/etf_book_live_quote.py` | - | behind, drift, changed | - |
| etf_book_lookahead | `scripts/etf_book_lookahead_audit.py` | CURRENT | behind, moved, drift | CHECK OK: LOOKAHEAD_PRESENT · one-bar price 1.31 pp/yr · mark basis -0.34 pp/yr · 196 faces inherit it |
| etf_book_lookahead_write | `scripts/etf_book_lookahead_audit.py` | CURRENT | behind, moved, drift | {"mode": "refresh", "status": "UPSTREAM_BEHIND", "face_bar": "2026-12-18", "upstream_bar": "2026-12-14", "ran": false, " |
| etf_book_lot_floor | `scripts/etf_book_lot_floor.py` | CURRENT | drift | 1,000,000 元账户上，15 个可测品种里有 9 个没法定大小——一手就已经超过账户的 30%（最大的一手是 TS 的 2,056,920 元；最小的是 588000 的 142 元） |
| etf_book_lot_ladder | `scripts/etf_book_lot_ladder.py` | - | drift, changed | - |
| etf_book_min_capital | `scripts/etf_book_min_capital.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-18 by this script (rab415e45baf53b19) |
| etf_book_open_slicing | `scripts/etf_book_open_slicing.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-18 by this script (r6307ce38620cffac) |
| etf_book_order | `scripts/etf_book_order.py` | CURRENT | behind, moved, advanced, drift, changed | price basis: repaired 165 flip prints on 156 symbols before any measurement |
| etf_book_order_card | `scripts/etf_book_order.py` | CURRENT | behind, moved, advanced, drift, changed | card-config ticket: 2026-12-18 / NAV 1,000,000 / 12 names / k=0.843 / cash 15.9% |
| etf_book_overnight_gap | `scripts/etf_book_overnight_gap.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-18 by this script (r5f1affefbf42194b) |
| etf_book_phase_atlas | `scripts/etf_book_phase_atlas.py` | - | moved, drift | - |
| etf_book_phase_atlas_write | `scripts/etf_book_phase_atlas.py` | - | moved, drift | - |
| etf_book_pre2020_write | `scripts/etf_book_pre2020.py` | CURRENT | behind, moved, drift | {"mode": "refresh", "status": "REFRESH_NOOP", "face_bar": "2026-12-18", "upstream_bar": "2026-12-18", "ran": false} |
| etf_book_preflight | `scripts/etf_book_preflight.py` | - | behind, drift | - |
| etf_book_premium_leak_write | `scripts/etf_book_premium_leak.py` | - | drift | - |
| etf_book_production | `scripts/etf_book_production.py` | CURRENT | behind, moved, drift, changed | n5_base {'cagr': 0.157, 'sharpe': 1.011, 'maxdd': -0.1577, 'vol': 0.1632, 'years': 6.96} |
| etf_book_registry | `scripts/etf_book_registry.py` | - | behind, moved, changed | - |
| etf_book_restatement_shadow | `scripts/etf_book_restatement_shadow.py` | CURRENT | moved, changed | shadow on real products: bar 2026-12-17 published nav=1.45536571 ret=-0.0020072 -> settled nav=1.45869521 ret=+0.0002759 |
| etf_book_return_regime | `scripts/etf_book_return_regime.py` | CURRENT | behind, moved, advanced, drift | cutoff 2026-12-18 / cash rate observed 1.965% -> today 1.425% (2026-12-18) / quote lag 0 bar(s) |
| etf_book_settle_audit | `scripts/etf_book_forward_settle_audit.py` | CURRENT | behind, moved, drift | VERDICT no_drift / ledger live / ledger re-derives clean / 23 published bar(s) restated after publication, 23 of them in |
| etf_book_shock_day | `scripts/etf_book_shock_day.py` | CURRENT | drift | wrote results\etf_book_shock_day.json (verdict BETA_MATCHED) |
| etf_book_size_rulers | `scripts/etf_book_size_rulers_decision.py` | - | behind, moved, drift | - |
| etf_book_size_rulers_write | `scripts/etf_book_size_rulers_decision.py` | CURRENT | behind, moved, drift | panel: loading |
| etf_book_spanning | `scripts/etf_book_spanning.py` | CURRENT | drift | { |
| etf_book_underwater | `scripts/etf_book_underwater.py` | CURRENT | moved | { |
| etf_book_universe_lock | `scripts/etf_book_universe_lock.py` | CURRENT | behind, moved | CHECK OK: MIXED_ACROSS_PHASES (delta +0.22pp over 4 phases, control reproduces both published arms) |
| etf_book_universe_lock_write | `scripts/etf_book_universe_lock.py` | CURRENT | behind, moved | panel (5305, 1563) first=2005-02-23 last=2026-12-18 flips=169  66.7s |
| etf_book_volgate | `scripts/etf_book_volgate.py` | CURRENT | moved, drift | {"verdict": "REFUSE_AS_OVERLAY", "excess_pp": {"gate_long": -9.97, "gate_mid": -10.5, "gate_half": -4.99, "gate_long_x": |
| etf_book_width_audit | `scripts/etf_book_width_audit.py` | UNPROBED_TIMEOUT | drift | TIMEOUT after 11s (attempt 1 of 4) |
| etf_book_width_null_production | `scripts/etf_book_width_null_production.py` | - | （一个都没有） | - |
| etf_book_width_positive_control | `scripts/etf_book_width_positive_control.py` | - | （一个都没有） | - |
| etf_equity_alpha | `scripts/etf_equity_alpha.py` | CURRENT | behind, moved, advanced, drift, changed | no-op: face already priced on panel bar 2026-12-18 by this script (rb1ab57459709b996) |
| etf_lowvol_book | `scripts/etf_lowvol_book.py` | CURRENT | behind, moved, changed | panel 5305 bars x 1674 symbols in 28.1s |
| etf_nobond_vt | `scripts/etf_nobond_vt.py` | - | moved | - |
| etf_paper_signal | `scripts/etf_paper_signal.py` | - | drift | - |
| etf_pool_survival | `scripts/etf_pool_survival.py` | - | behind | - |
| etf_premium | `scripts/etf_premium_face.py` | CURRENT | behind, moved, drift, changed | fetch: no-op -- not a trading session (2026-12-20) |
| etf_premium_universe_audit | `scripts/etf_premium_universe_audit.py` | - | moved, drift | - |
| etf_premium_universe_audit_write | `scripts/etf_premium_universe_audit.py` | CURRENT | moved, drift | universe 25 sessions: 1670 -> 1669 (max 1670 @ 2026-11-20), decay 1 (0.06%) |
| etf_sign_cells | `scripts/etf_sign_cells.py` | CURRENT | behind, moved, changed | no-op: face already priced on panel bar 2026-12-18 by this script (rc4efac62d72dbfb7) |
| etf_sign_enum | `scripts/etf_sign_enum.py` | CURRENT | changed | panel 5305 bars x 1674 symbols loaded in 27.3s |
| etf_sign_pit | `scripts/etf_sign_pit.py` | CURRENT | drift, changed | { |
| etf_sign_pit_combo | `scripts/etf_sign_pit_combo.py` | CURRENT | behind, drift | no-op: face already priced on panel bar 2026-12-18 by this script (ra521df192dfd285c) |
| etf_sign_stability | `scripts/etf_sign_stability.py` | CURRENT | drift, changed | panel 5305 bars x 1674 symbols, cutoff 2026-12-18 (27.2s) |
| event_exec_gate | `scripts/event_exec_gate.py` | CURRENT | moved | fresh: panel_last_bar=2026-12-18 evidence_cutoff=2026-12-11 (page re-derived, no rebuild) |
| event_exec_gate_audit | `scripts/event_exec_gate.py` | CURRENT | moved | {"scanned": 4754, "claiming_admission": {"published": 5, "probe": 252}, "unpriced": {"published_trading": 0, "published_ |
| execution_admission_gap | `scripts/etf_book_execution_admission_gap.py` | - | （一个都没有） | - |
| face_consumer_census | `scripts/face_consumer_census.py` | - | （一个都没有） | - |
| face_input_staleness | `Tools/face_input_staleness.py` | - | behind, moved | - |
| floor_memory | `scripts/etf_book_floor_memory.py` | - | drift | - |
| floor_memory_write | `scripts/etf_book_floor_memory.py` | - | drift | - |
| floor_provenance | `scripts/etf_book_floor_provenance.py` | - | behind, moved, drift, changed | - |
| floor_provenance_write | `scripts/etf_book_floor_provenance.py` | - | behind, moved, drift, changed | - |
| floor_toll | `scripts/etf_book_floor_toll.py` | - | drift | - |
| floor_toll_write | `scripts/etf_book_floor_toll.py` | - | drift | - |
| fund_premium | `scripts/update_fund_premium.py` | - | behind | - |
| fund_statements | `scripts/update_fund_statements.py` | - | drift | - |
| fundamental | `scripts/update_fundamental.py` | - | drift | - |
| futures_book_marks | `scripts/futures_book_marks.py` | CURRENT | behind, drift | futures_book_marks: verdict BOOK_MARKS_SUPPORTED / 0 unbacked mark(s) / CNY 0 |
| futures_overlay_fliprate | `scripts/futures_overlay_fliprate.py` | CURRENT | moved, changed | tsmom60 lookback=60 |
| futures_overlay_fliprate_paths | `scripts/futures_overlay_fliprate_paths.py` | CURRENT | moved | cells: full, is, oos, lag2, lag3, loo_AU, loo_IC, loo_IF, loo_IH, loo_IM, loo_RB, loo_SC, loo_T, loo_TF, loo_TS |
| futures_overlay_sweep | `scripts/futures_overlay_sweep.py` | CURRENT | （一个都没有） | tsmom60  window 2020-01-06..2026-12-18  bars 1686  corr 0.072 |
| futures_panel_gaps | `scripts/futures_panel_gaps.py` | CURRENT | moved, changed | verdict=SOURCE_SERVES_NONE_CONTROL_HELD |
| futures_panel_provenance | `scripts/futures_panel_provenance.py` | CURRENT | behind, moved, drift | panel data/futures_contracts cutoff 2026-12-18 / writer scripts/update_futures_contracts.py (every S6 chain pass (Tools/ |
| futures_tsmom_signal | `scripts/futures_tsmom_signal.py` | CURRENT | behind, moved, drift, changed | [tsmom] bar=2026-12-18 legs=10 gross=3.00 long=3/short=7/flat=0 stale=False |
| gpu_face | `Tools/gpu_face.py` | - | behind, drift | - |
| grid_paper | `scripts/grid_paper.py` | - | （一个都没有） | - |
| group_root_dialect_census | `scripts/group_root_dialect_census.py` | - | moved, drift, changed | - |
| group_root_sweep | `scripts/group_root_sweep.py` | - | drift | - |
| half_year_provenance | `scripts/etf_book_half_year_provenance.py` | - | （一个都没有） | - |
| half_year_provenance_write | `scripts/etf_book_half_year_provenance.py` | - | （一个都没有） | - |
| idx_fut_basis | `scripts/idx_fut_basis.py` | CURRENT | drift | verdict=OPEN C1=True C2=True C3=True |
| idx_fut_basis_timing | `scripts/idx_fut_basis_timing.py` | CURRENT | behind, drift | {"verdict": "RULE", "passing": ["IF", "IC", "IH", "IM"], "out": "K:\\Fluxgroup\\FluxGroup\\quant\\bigmoney\\results\\idx |
| idx_fut_basis_wait | `scripts/idx_fut_basis_wait.py` | CURRENT | drift | {"pooled": "HOLD-ALWAYS", "waiting": ["IH"], "out": "K:\\Fluxgroup\\FluxGroup\\quant\\bigmoney\\results\\idx_fut_basis_w |
| idx_fut_carry_capital | `scripts/idx_fut_carry_capital.py` | CURRENT | moved, drift, changed | cash 1.315% (2026)  evidence_cutoff 2026-12-18 |
| idx_fut_carry_capital_ladder | `scripts/idx_fut_carry_capital_ladder.py` | CURRENT | （一个都没有） | IC: 1 lot = 94,998 CNY/yr (9.4998% of 1,000,000) / budget at 8% = 80,000 / readings 0/1/4 -> THE_RULER_DECIDES_THE_LOTS |
| idx_fut_carry_margin | `scripts/idx_fut_carry_margin.py` | CURRENT | moved, drift, changed | wrote K:\Fluxgroup\FluxGroup\quant\bigmoney\results\idx_fut_carry_margin.json |
| idx_fut_carry_open_capital | `scripts/idx_fut_carry_open_capital.py` | CURRENT | moved, changed | IC capital=1,000,000 short=187,469 first_rung=1,187,469 desk=4 executable=0 (WITHDRAWN) |
| idx_fut_carry_paper | `scripts/idx_fut_carry_paper.py` | CURRENT | behind, changed | idx_fut_carry_paper: 0 bar(s) appended |
| idx_fut_carry_risk | `scripts/idx_fut_carry_risk.py` | CURRENT | behind, moved, drift | carry risk: cutoff=2026-12-18 elapsed=39.9s candidates=['IC', 'IM'] |
| idx_fut_carry_sizing_spec | `scripts/idx_fut_carry_sizing_spec.py` | CURRENT | （一个都没有） | IC rule=0 lots (0.8421) state=BELOW_FIRST_RUNG ticket=4/OUT_OF_RULER first_rung=1,187,469 |
| idx_fut_contract_roll | `scripts/idx_fut_contract_roll.py` | CURRENT | behind, moved, changed | contract roll: cutoff=2026-12-18 recall_size=16.2 recall_cal=49.6 admitted=['IC', 'IF', 'IM'] -> K:\Fluxgroup\FluxGroup\ |
| idx_fut_desk_sheet | `scripts/idx_fut_desk_sheet.py` | CURRENT | behind, drift | wrote K:\Fluxgroup\FluxGroup\quant\bigmoney\results\idx_fut_desk_sheet.json (cutoff=2026-12-18 capital=1000000 candidate |
| idx_fut_leverage_washout | `scripts/idx_fut_leverage_washout.py` | CURRENT | drift, changed | wrote results\idx_fut_leverage_washout.json |
| idx_fut_real_nav | `scripts/idx_fut_real_nav.py` | CURRENT | moved | real-roll book: admitted gross=['IC', 'IF', 'IM'] net=['IC', 'IF', 'IM'] weakest breakeven=7.64bp (cutoff 2026-12-18) |
| idx_fut_roll_cost | `scripts/idx_fut_roll_cost.py` | CURRENT | drift, changed | roll cost: measured median {'IF': 19.843, 'IC': 30.792, 'IH': 21.071, 'IM': 28.232} / admitted floor=['IC', 'IF', 'IM']  |
| idx_fut_roll_gap | `scripts/idx_fut_roll_gap.py` | CURRENT | moved, drift | { |
| json_face_guard | `Tools/json_face_guard.py` | CURRENT | behind, drift | {"scope": "results", "checked": 11240, "clean": 11236, "verdict": "CLEAN"} |
| ladder_face | `Tools/fill_ladder.py` | CURRENT | drift, changed | [ladder-face] ready=0 floor=3 / catalog 23 rows: spent 22 / blocked 1 / lane_foreign 0 / available 0 -> EXHAUSTED_NO_LAW |
| ladder_write | `Tools/fill_ladder.py` | CURRENT | drift, changed | [ladder] machine=bm-c compatible_ready=0 floor=3 |
| ladderdropcarrier | `scripts/e39_panel_census.py` | - | behind, moved, advanced, drift, changed | - |
| lane_ownership_declaration | `scripts/lane_ownership_declaration.py` | CURRENT | moved, drift, changed | lane ownership declaration -> docs\lane_ownership\DECLARATION-2026-12-20.md |
| lane_roster_disk_audit | `scripts/lane_roster_disk_audit.py` | CURRENT | behind | lanes=9 defects=['astock_daily'] cutoff=2026-12-18 |
| lane_roster_disk_audit_pre_page | `scripts/lane_roster_disk_audit.py` | - | behind | - |
| lane_silence | `scripts/lane_silence_audit.py` | CURRENT | behind, drift | lane_silence[bm-c] SILENT_GAP rounds=30/452 median_gap=2.4min longest=2026-12-19T22:21..2026-12-20T13:00 (gap 878.2..887 |
| live_size_provenance | `scripts/etf_book_live_size_provenance.py` | - | （一个都没有） | - |
| live_size_provenance_write | `scripts/etf_book_live_size_provenance.py` | - | （一个都没有） | - |
| machine_health_face | `Tools/machine_health_face.py` | - | drift | - |
| machine_health_write | `Tools/machine_health_face.py` | - | drift | - |
| market_clock | `scripts/market_clock_call.py` | CURRENT | behind, moved, changed | call written: K:\Fluxgroup\FluxGroup\quant\bigmoney\results\market_clock\CALL-2026-12-18.md cell=RED_COOL sleeves=1 acti |
| market_regime | `scripts/market_regime.py` | CURRENT | drift, changed | regime state -> K:\Fluxgroup\FluxGroup\quant\bigmoney\results\regime_state.json |
| marks_capture | `scripts/update_intraday_marks.py` | - | moved | - |
| marks_coverage | `scripts/marks_coverage.py` | - | drift | - |
| minute_feed | `scripts/update_minute_feed.py` | - | behind, drift | - |
| open_gap | `scripts/etf_book_open_gap.py` | - | （一个都没有） | - |
| open_gap_write | `scripts/etf_book_open_gap.py` | - | （一个都没有） | - |
| page_repeat_guard | `Tools/page_repeat_guard.py` | - | （一个都没有） | - |
| paper_cash_value | `scripts/paper_cash_value.py` | - | moved, drift, changed | - |
| paper_equity_recheck | `scripts/paper_equity_recheck.py` | - | behind, moved, advanced, drift | - |
| partial_year_caliber | `scripts/etf_book_partial_year_caliber.py` | - | moved, changed | - |
| permission_vs_size | `scripts/etf_book_permission_vs_size.py` | - | moved, drift | - |
| permission_vs_size_write | `scripts/etf_book_permission_vs_size.py` | - | moved, drift | - |
| phase_depth | `scripts/etf_book_phase_depth.py` | CURRENT | moved | CHECK OK: 3 arms re-derived from 120 rows; trends SAMPLING_IS_NOT_THE_LIMIT |
| phase_depth_write | `scripts/etf_book_phase_depth.py` | CURRENT | moved | REFRESH_NOOP evidence_cutoff=2026-12-18 (the panel has not moved) |
| phase_stub | `scripts/etf_book_phase_stub.py` | CURRENT | moved, changed | CHECK OK: 3 arms re-derived from 120 rows; words STUB_IS_THE_SPREAD |
| phase_stub_write | `scripts/etf_book_phase_stub.py` | CURRENT | moved, changed | REFRESH_NOOP evidence_cutoff=2026-12-18 (the panel has not moved) |
| positions_ledger_write | `scripts/etf_book_positions.py` | CURRENT | behind, moved, drift, changed | verdict=PRINTED_ROWS_REBUILD_THE_BOOK unexplained_cny=0 rows=0 ledger=kept base_gap_cny=0.0 |
| positions_unpriced_bar | `scripts/etf_book_positions_unpriced_repro.py` | - | （一个都没有） | - |
| premium_choice | `scripts/etf_book_premium_choice.py` | - | behind, moved, drift, changed | - |
| premium_choice_write | `scripts/etf_book_premium_choice.py` | - | behind, moved, drift, changed | - |
| premium_forward | `scripts/etf_book_premium_forward.py` | - | behind, moved, drift, changed | - |
| premium_forward_write | `scripts/etf_book_premium_forward.py` | - | behind, moved, drift, changed | - |
| premium_leak | `scripts/etf_book_premium_leak.py` | - | drift | - |
| premium_percentile | `scripts/etf_book_premium_percentile.py` | - | behind, moved, drift, changed | - |
| premium_percentile_write | `scripts/etf_book_premium_percentile.py` | CURRENT | behind, moved, drift, changed | history: union -- 4653 published row(s) this build could not see are kept |
| premium_persistence | `scripts/etf_book_premium_persistence.py` | - | behind, drift | - |
| premium_persistence_write | `scripts/etf_book_premium_persistence.py` | - | behind, drift | - |
| premium_session_delta | `scripts/etf_premium_session_delta.py` | - | moved, drift, changed | - |
| premium_session_delta_write | `scripts/etf_premium_session_delta.py` | - | moved, drift, changed | - |
| premium_subscription | `scripts/etf_book_premium_subscription.py` | - | behind, moved, advanced, changed | - |
| premium_subscription_write | `scripts/etf_book_premium_subscription.py` | - | behind, moved, advanced, changed | - |
| punctuality | `scripts/etf_book_punctuality.py` | - | behind, moved, drift | - |
| punctuality_write | `scripts/etf_book_punctuality.py` | - | behind, moved, drift | - |
| py_watermark | `scripts/py_watermark.py` | CURRENT | changed | {"ts": "2026-12-20 19:11:49", "epoch": 1797765103.0, "machine": "bm-c", "cpu_total_pct": 57.0, "cores": 32, "py_cpu_pct" |
| reader_text_audit | `scripts/reader_text_audit.py` | - | drift | - |
| rebal_adoption | `scripts/etf_book_rebal_adoption.py` | - | behind, moved, drift | - |
| rebal_adoption_write | `scripts/etf_book_rebal_adoption.py` | - | behind, moved, drift | - |
| rebalance_permission | `scripts/etf_book_rebalance_permission.py` | - | drift, changed | - |
| rebalance_permission_write | `scripts/etf_book_rebalance_permission.py` | - | drift, changed | - |
| refusal_caliber_adoption | `scripts/etf_book_admission_refusal_caliber_adoption.py` | - | changed | - |
| refusal_caliber_adoption_write | `scripts/etf_book_admission_refusal_caliber_adoption.py` | - | changed | - |
| regime_cap_vs_book | `scripts/regime_cap_vs_book.py` | - | behind, moved, drift, changed | - |
| regime_dualarm | `scripts/regime_gate_dualarm.py` | - | （一个都没有） | - |
| regime_thermo | `scripts/regime_thermo_build.py` | - | （一个都没有） | - |
| rev_osc_export | `scripts/rev_osc_signal_export.py` | - | drift, changed | - |
| reviewwindowcross | `scripts/e39_panel_census.py` | - | behind, moved, advanced, drift, changed | - |
| reviewwindowfloor | `scripts/e39_panel_census.py` | - | behind, moved, advanced, drift, changed | - |
| ruler_election | `scripts/etf_book_admission_ruler_election.py` | - | drift, changed | - |
| ruler_election_write | `scripts/etf_book_admission_ruler_election.py` | - | drift, changed | - |
| scorecard | `scripts/strategy_scorecard.py` | CURRENT | drift, changed | lane_io single-writer guard: results/strategy_scorecard.json host=bm-a heartbeat stale 46042min -> stale-takeover derive |
| scorecard_daily | `scripts/daily_scorecard.py` | - | （一个都没有） | - |
| sizing_prereg | `scripts/etf_book_sizing_prereg.py` | - | behind, moved, drift, changed | - |
| sizing_prereg_write | `scripts/etf_book_sizing_prereg.py` | - | behind, moved, drift, changed | - |
| smoke_red_triage | `scripts/smoke_red_triage.py` | CURRENT | behind, moved, drift | smoke red triage: 0 red of 965 legs (face ts 2026-12-13T14:09:13) |
| supply_calendar | `scripts/supply_calendar_face.py` | CURRENT | changed | supply_calendar_face: no candidate passes its calendar (4 refused): nobond_vt08_adopted: UNADJUDICABLE_PHASE via Y4_top2 |
| supply_calendar_refresh | `scripts/supply_calendar_face.py` | - | changed | - |
| supply_candidates | `scripts/supply_candidate_face.py` | CURRENT | moved, drift, changed | supply_candidate_face: AGENDA_DEBT ready=0 startable=0 shortfall=3 |
| supply_gate_decision | `scripts/etf_book_supply_gate_decision.py` | - | moved, drift | - |
| system_v1 | `scripts/system_v1_paper.py` | - | behind, changed | - |
| t24_paper | `scripts/t24_prospect_paper.py` | - | drift | - |
| t24_promote | `scripts/t24_prospect_promotion.py` | - | （一个都没有） | - |
| t35_export | `scripts/t35_paper_export.py` | - | changed | - |
| t35_open_fill_verify | `scripts/t35_open_fill_verify.py` | - | （一个都没有） | - |
| ths_panel | `scripts/update_ths_panel.py` | - | moved, drift, changed | - |
| token_meter | `scripts/token_meter.py` | - | （一个都没有） | - |
| treasury_curve_mask_audit | `scripts/treasury_curve_mask_audit.py` | CURRENT | drift | rendered K:\Fluxgroup\FluxGroup\quant\bigmoney\research\TREASURY_CURVE_MASK_AUDIT.md |
| treasury_curve_spread | `scripts/treasury_curve_spread.py` | CURRENT | （一个都没有） | { |
| tree_shrink | `Tools/tree_shrink_guard.py` | - | behind, drift | - |
| tree_shrink_gates | `Tools/tree_shrink_guard.py` | - | behind, drift | - |
| tree_shrink_group | `Tools/tree_shrink_guard.py` | - | behind, drift | - |
| update_astock_daily | `scripts/update_astock_daily.py` | CURRENT | behind, moved | TAKEOVER: declared stale takeover of bm-b lane by bm-c -- owner bm-b silent 1230.6h >= 120min |
| update_etf_daily | `scripts/update_etf_daily.py` | CURRENT | behind, moved, drift, changed | TAKEOVER: declared stale takeover of bm-b lane by bm-c -- owner bm-b silent 1230.6h >= 120min |
| update_etf_wide | `scripts/update_etf_wide.py` | CURRENT | behind, moved, drift | { |
| update_etf_wide_quote | `scripts/update_etf_wide.py` | CURRENT | behind, moved, drift | { |
| update_futures | `scripts/update_futures.py` | CURRENT | behind, drift | TAKEOVER: declared stale takeover of bm-a's futures lane by bm-c -- owner bm-a silent 767.4h >= 120min / rows land in th |
| update_heat | `scripts/update_heat.py` | CURRENT | moved, advanced, drift | TAKEOVER: declared stale takeover of bm-a's heat lane by bm-c -- owner bm-a heartbeat silent 767.4h >= 120min / rows lan |
| update_index_daily | `scripts/update_index_daily.py` | CURRENT | behind, drift | index_daily: no-op (all 4 codes cover 2026-12-18) |
| update_lhb | `scripts/update_lhb.py` | CURRENT | behind, moved, changed | TAKEOVER: declared stale takeover of bm-a's lhb lane by bm-c -- owner bm-a silent 767.4h >= 120min / rows land in this m |
| update_lhb_inst | `scripts/update_lhb_inst.py` | CURRENT | drift | lhb_inst: no-op (cutoff 2026-12-18 == expected 2026-12-18) |
| update_moneyflow | `scripts/update_moneyflow.py` | CURRENT | behind, moved, drift, changed | spawned detached rank pass: rank stamp 2026-11-20 lags expected 2026-12-18 |
| update_options | `scripts/update_options.py` | CURRENT | behind | [RETIRED] update_options: options face closed per O-20261009-1105 (consumer audit: historical wave-2 batch only, zero fo |
| update_repo | `scripts/update_repo.py` | CURRENT | behind, drift | TAKEOVER: declared stale takeover of bm-a repo-rates lane by bm-c -- owner bm-a heartbeat silent 767.5h >= 120min |
| update_sina_mf | `scripts/update_sina_mf.py` | CURRENT | drift, changed | no-op: panel cutoff 2026-11-24 within 20 trading days of 2026-12-18 (rolling 250td window keeps it gapless) -> zero netw |
| update_zt_pool | `scripts/update_zt_pool.py` | CURRENT | drift | no-op: panel covers all bar-landed trading days |
| vt_ladder | `scripts/etf_book_vt_ladder.py` | - | moved, drift | - |
| vt_ladder_check | `scripts/etf_book_vt_ladder.py` | - | moved, drift | - |
| vt_phases | `scripts/etf_book_vt_phases.py` | - | moved, changed | - |
| vt_phases_check | `scripts/etf_book_vt_phases.py` | - | moved, changed | - |
| weight_provenance | `scripts/etf_book_weight_provenance.py` | - | behind, moved | - |
| weight_provenance_write | `scripts/etf_book_weight_provenance.py` | - | behind, moved | - |
| y4_denominator | `scripts/etf_book_y4_denominator.py` | CURRENT | moved | CHECK OK: 40 phases x 3 denominators reproduce; source sha pinned; page block byte-identical |
| y4_denominator_refresh | `scripts/etf_book_y4_denominator.py` | CURRENT | moved | STALE: the source face moved since this face was derived (sha 1a3d1adc1ffc.. vs a4a01bd54e01..) |
| year_line_reach | `scripts/etf_book_year_line_reach.py` | - | moved | - |
| year_line_reach_write | `scripts/etf_book_year_line_reach.py` | - | moved | - |

## 这张面不回答什么

- 它不判这些面算得对不对：`CURRENT` 只说明此刻是绿的。

- 它不替你决定「该给哪条腿补写者」：`STALE_UNPAYABLE` 只说明这条腿的检查已经会描述上游移动，缺的是一条 `run` 命令；`SILENT_FREEZE` 连词都没有。

- 一次被预算截断的扫是 `INCOMPLETE_SWEEP`，红名单只覆盖已探子集（进度在 `results/_checkonly_audit_progress.json`，重跑同一条命令继续）。

复现：`python scripts\chain_contract_checkonly_audit.py run`（可续跑，约 900.2s）；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。

