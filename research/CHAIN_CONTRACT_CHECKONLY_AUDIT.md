# 没有写者的那一半链腿

> 生成 2026-12-13T19:27:43+0800 ｜ 链 `Tools\s6_chain_bmc.py` ｜ 580 腿 / 318 条带写者 / **262 条只有检查**

## 一句话

r2841 只量了带写者的 317 条腿：写者只在探针印出 **STALE** 时才被买（r1934/r1850）。剩下 262 条腿**没有写者**——它们红了就没有任何人能被买，面会一直红到有人手动重生。这张面第一次给这半条链定价。

读数：**262 条只有检查的腿里，1 条今天红着**（STALE_UNPAYABLE 0 ／ SOURCE_BLOCKED 1 ／ SILENT_FREEZE 0 ／ DEFECT_RED 0 ／ UNEXPLAINED_RED 0），0 条未探到。判词 **CHECKONLY_SOURCE_BLOCKED**。

## 逐腿

| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |
|---|---|---|---|---|
| lane_source_truth | `scripts/lane_source_truth.py` | SOURCE_BLOCKED | behind | astock_daily   PASS                   panel_tail=2026-12-11 expected=2026-12-11 files=40/5221 log_fail=0/0 |
| admission_eta | `scripts/etf_book_admission_eta.py` | CURRENT | drift, changed | eta check: identity_ok=True max/d/=0.0 books=3 |
| admission_eta_write | `scripts/etf_book_admission_eta.py` | CURRENT | drift, changed | nobond_vt08_adopted      today failing=Y4_top2_share  eta(Y-GATE/median, worst phase)=2 |
| admit_cost_ladder | `scripts/etf_book_admit_cost_ladder.py` | CURRENT | behind, moved, drift, changed | [check] OK / verdict=PASS_IS_A_COST_ASSUMPTION / n_arms=4 survivors_20bp=[] / problems=[] |
| admit_cost_ladder_write | `scripts/etf_book_admit_cost_ladder.py` | CURRENT | behind, moved, drift, changed | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel and both quoted faces are unmoved) |
| aggr_paper | `scripts/aggressive_lab.py` | CURRENT | drift, changed | aggr paper: marks already at panel cutoff 2026-12-11 -- no-op (idempotent) |
| ah_panel | `scripts/ah_panel_puller.py` | CURRENT | behind, moved, drift | panel fresh: panel cutoff 2026-12-11 covers target 2026-12-11 -- no-op |
| alloc_paper | `scripts/alloc_paper.py` | CURRENT | drift, changed | no-op: alloc_paper lane owned by bm-b, not this machine (bm-c) |
| b_layer | `-` | CURRENT | （一个都没有） | mask: 5222 codes / ok_static 3380 / excluded 1842 {'r1_loss': 1643, 'r2_st': 25, 'r1_loss+r2_st': 167, 'not_in_snapshot' |
| beta_paths | `scripts/etf_book_beta_paths.py` | CURRENT | behind, moved, drift | CHECK UNDECIDABLE @ 2026-12-11 :: the two windows differ by 0.0164 beta=1.64pp of size, and the same book over another s |
| beta_paths_write | `scripts/etf_book_beta_paths.py` | CURRENT | behind, moved, drift | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| build_status | `-` | CURRENT | （一个都没有） | lane_io single-writer guard: results/dashboard_status.json host=bm-a heartbeat stale 35952min -> stale-takeover derive b |
| cal_audit | `scripts/exchange_calendar_audit.py` | CURRENT | behind, moved, changed | data_lag_audit: in_sync / calendar 1990-12-19..2026-12-31 (8797d) / expected 2026-12-11 / active 1719/1725 syms effectiv |
| calendar_distance | `scripts/etf_book_calendar_distance.py` | CURRENT | drift, changed | {"verdict": "WAIT_ON_A_WATCHABLE_NUMBER", "sentence": "nobond_base is 0.31pp of 2026 return away from ADMIT; the remaini |
| capacity_at_size | `scripts/etf_book_capacity_at_size.py` | CURRENT | changed | {"ok": true, "problems": [], "verdict": "ADMIT_AT_THIS_SIZE", "reading_pct": 0.1626} |
| capacity_at_size_write | `scripts/etf_book_capacity_at_size.py` | CURRENT | changed | {"artifact": "etf_book_capacity_at_size", "ok": true, "no_op": false, "reason": "INPUTS_CHANGED", "input_key": "602cf348 |
| capital_placement | `scripts/capital_placement.py` | CURRENT | （一个都没有） | cap=300,000      best=etf_book         spread=CNY 12,150 |
| card_ledger_guard | `Tools/card_ledger_guard.py` | CURRENT | （一个都没有） | card_ledger_guard: CLEAN head=656 tree=656 max=692->692 lost=[] levels={'##': 376, '###': 280}  / out-of-order pairs in  |
| cash_vehicle | `scripts/etf_book_cash_vehicle.py` | CURRENT | moved | PASS every vehicle is on the receipt (got 4) |
| cash_vehicle_write | `scripts/etf_book_cash_vehicle.py` | CURRENT | moved | [cash_vehicle] {'start': '2020-07-16', 'end': '2026-12-11', 'bars': 1555} (1555 bars) |
| ceo_live_usage | `scripts/ceo_live_usage.py` | CURRENT | behind, moved, drift, changed | ceo_live_usage: K:\Fluxgroup\FluxGroup\quant\bigmoney\docs\live_usage\LIVE-2026-12-13.md (+ .json twin + LIVE-latest poi |
| chain_writer_audit | `Tools/chain_writer_audit.py` | CURRENT | behind, moved | verdict                                        CHECK_WITHOUT_WRITER |
| chain_writer_audit_check | `Tools/chain_writer_audit.py` | CURRENT | behind, moved | check: 8 faces checked, 8 known check-only, 0 newly paired |
| compute_audit | `scripts/compute_audit.py` | CURRENT | drift, changed | {"ts": "2026-12-13 18:35:42", "machine": "bm-c", "audit_version": "v2.4.3", "cpu_total_pct": 19.0, "py_cpu_pct": 0.0, "c |
| concentration_levers | `scripts/etf_book_concentration_levers.py` | CURRENT | behind, moved, drift | [check] CHECK_OK  verdict=Y4_PASSABLE_WITHOUT_A_TOLL  arms=7  control_cagr=11.4200 |
| concentration_levers_write | `scripts/etf_book_concentration_levers.py` | CURRENT | behind, moved, drift | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel and the quoted receipt are unmoved) |
| count_only_claims | `scripts/count_only_claims.py` | CURRENT | （一个都没有） | {"host": "bm-c", "verdict_counts": {"NAMES_PARTIAL": 3, "COUNT_DISAGREES": 1, "COUNT_CHECKED_LOCAL": 1, "COUNT_CHECKED_T |
| cut_gate_pass | `scripts/etf_book_cut_gate_pass.py` | CURRENT | moved | PASS three arms published (got 3) |
| cut_gate_pass_write | `scripts/etf_book_cut_gate_pass.py` | CURRENT | moved | no-op: receipt already priced at permission k=0.402137 on decision date 2026-12-09 (panel cutoff 2026-12-11) -- same inp |
| cut_order_gap | `scripts/etf_book_cut_order_gap.py` | CURRENT | behind, moved, drift, changed | [check] 9/9 OK |
| cut_order_gap_write | `scripts/etf_book_cut_order_gap.py` | CURRENT | behind, moved, drift, changed | { |
| daily_report | `scripts/daily_report.py` | CURRENT | behind, drift, changed | daily report written: REPORT-2026-12-13.md/.json faces=5 token=1 |
| data_lane_freshness | `scripts/data_lane_freshness.py` | CURRENT | behind, moved, advanced, drift, changed | retired  options        tail=2026-09-30 missing=47 |
| data_lane_freshness_close | `scripts/data_lane_freshness.py` | CURRENT | behind, moved, advanced, drift, changed | retired  options        tail=2026-09-30 missing=47 |
| data_lane_tail_certification | `scripts/data_lane_freshness.py` | CURRENT | behind, moved, advanced, drift, changed | certified  futures        full=2026-12-11  sample=2026-12-11  files=10/10 holders=10 laggards=0 (carried, scanned 2026-1 |
| decision_line | `scripts/etf_book_decision_line.py` | CURRENT | moved, drift, changed | CHECK_OK 4 fields re-derived from the same receipts |
| decision_line_write | `scripts/etf_book_decision_line.py` | CURRENT | moved, drift, changed | NO_CUT_OWED |
| derisk_rule | `scripts/etf_book_derisk_rule.py` | CURRENT | moved | CHECK_OK rules=5 answer=NO_RULE_CLEARS_BOTH |
| derisk_rule_write | `scripts/etf_book_derisk_rule.py` | CURRENT | moved | none          top2=0.7019 cagr=0.1574 mdd=-0.1577 de_risk=0.00 verdict=CONDITIONAL |
| divlowvol_live_track | `scripts/divlowvol_live_track.py` | CURRENT | moved, drift, changed | {"face": "DIVLOWVOL-LIVE-TRACK", "list_as_of": "2026-12-02", "entry_bar": "2026-12-03", "cutoff": "2026-12-11", "window_ |
| divlowvol_live_track_check | `scripts/divlowvol_live_track.py` | CURRENT | moved, drift, changed | CHECK_OK DIVLOWVOL-LIVE-TRACK window 2026-12-03..2026-12-11 n=20 ret=+3.37% net=+3.28% (cost ROTATION 9.38bp) bench=-1.3 |
| dualrun | `scripts/pool_dualrun_reconcile.py` | CURRENT | drift | [pool_dualrun] ZERO-DRIFT (merged view == shared blob, 751 entries, drift-free streak 51, cutoff 2026-12-11T10:45:00+08: |
| e33_ladder_census | `scripts/e33_ladder_census.py` | CURRENT | moved | read 15 faces (cutoff 2026-10-20) |
| etf_book_base_basis_audit | `scripts/etf_book_base_basis_audit.py` | CURRENT | drift | lane guard: docs/live_book is bm-a's face; this machine (bm-c) stdout-only, zero writes |
| etf_book_bets_face | `scripts/etf_book_bets_face.py` | CURRENT | （一个都没有） | { |
| etf_book_block_write | `scripts/etf_book_nav_envelope.py` | CURRENT | behind, moved, advanced, drift, changed | block length 1/5/10/20/40/60/120/250: the headline's LOCATION is stable (point pctile 47.6 to 51.6, CAGR p50 9.32 to 9.7 |
| etf_book_capacity_floor_gap | `scripts/etf_book_capacity_floor_gap.py` | CURRENT | moved, drift | etf_book_capacity_floor_gap: FLOOR_BEYOND_PRICED_ENVELOPE / floor 20000000 / best 13794151 (priced_envelope_R20) / gap 6 |
| etf_book_capacity_rule | `scripts/etf_book_capacity_rule.py` | CURRENT | （一个都没有） | window 2020-01-01 -> 2026-12-11 / rule live from 2020-07-15 / k mean 0.714 (min 0.309) |
| etf_book_card_track | `scripts/etf_book_card_track.py` | CURRENT | moved, drift | CARD-TRACK 2026-12-11 card=12 ledger=12 agreement=AGREE / weights maxdiff=3.2e-05 scale=0.8428/0.8428 cash=0.1572/0.1572 |
| etf_book_cash_caliber_band | `scripts/etf_book_cash_caliber_band.py` | CURRENT | moved, drift | repo bars 2020-01-03..2026-12-11 n=1682 |
| etf_book_causal_headline | `scripts/etf_book_causal_headline.py` | CURRENT | moved, drift | causal headline: TABLE_PRINTS_BOTH_ARMS / printed 9.5% vs declared 8.23% vs as-coded 9.54% / cutoff 2026-12-11 / 49.1s |
| etf_book_causal_rebuild | `scripts/etf_book_causal_rebuild.py` | CURRENT | behind, drift, changed | no-op: face already priced on panel bar 2026-12-11 by this script (r4bf135a2f55edbc4) |
| etf_book_ceo_page | `scripts/etf_book_ceo_page.py` | CURRENT | behind, moved, advanced, drift, changed | etf_book_ceo_page: no new bar -- today is 2026-12-13, the pricing day is 2026-12-11 and that page already exists; nothin |
| etf_book_concentration | `scripts/etf_book_concentration.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-11 by this script (r4d7b8e56b4fd6d52) |
| etf_book_day_delta_write | `scripts/etf_book_day_delta.py` | CURRENT | behind, moved, advanced, changed | DATA_ADVANCED moved=11114 clock=7 explained=0 unexplained=0 appeared=427 vanished=617 |
| etf_book_entry_gate | `scripts/etf_book_entry_gate.py` | CURRENT | behind, moved, drift | no-op: face already priced on panel bar 2026-12-11 by this script (r75189b7fb9360e36) |
| etf_book_entry_lag | `scripts/etf_book_entry_lag.py` | CURRENT | （一个都没有） | {"evidence_cutoff": "2026-12-11", "cell": "N5_R20_10bp", "verdict": "EXCESS_SURVIVES_CALIBER_FIX", "excess_printed_pp":  |
| etf_book_exec_delta | `scripts/etf_book_exec_delta.py` | CURRENT | behind, moved, drift, changed | 账上 4 只（**2026-11-10 那本**，不是今天的账） → 票面 5 只：从 2026-11-10 到 2026-12-11 要 卖 **392,404.90 元**、买 **401,918.80 元**，合计动 **794,32 |
| etf_book_exec_delta_check | `scripts/etf_book_exec_delta.py` | CURRENT | behind, moved, drift, changed | CHECK_OK rows=9 turnover=794323.70 verdict=SHEET_IMPLIES_A_SWAP |
| etf_book_exit_liquidity | `scripts/etf_book_exit_liquidity.py` | CURRENT | behind, drift | panel (5300, 1550) first=2005-02-23 last=2026-12-11 flips=169  38.3s |
| etf_book_flip_contamination | `scripts/etf_book_flip_contamination.py` | CURRENT | moved, changed | wrote results\etf_book_flip_contamination.json (verdict MATERIAL) |
| etf_book_forced_hold | `scripts/etf_book_forced_hold.py` | CURRENT | behind, moved, advanced, drift | panel (5300, 1550) first=2005-02-23 last=2026-12-11 flips=169  38.6s |
| etf_book_forward | `scripts/etf_book_forward.py` | CURRENT | behind, moved, drift, changed | ledger history: 22 of 36 published bar(s) restated after publication / 2026-10-29 1.0145364760 -> 1.0145314121 (factor 0 |
| etf_book_idle_cash | `scripts/etf_book_idle_cash.py` | CURRENT | moved, drift, changed | bond-free universe 1550, flips repaired 169 |
| etf_book_ih_hedge | `scripts/etf_book_ih_hedge.py` | CURRENT | （一个都没有） | beta=0.0747 corr=0.142 removable=2.0% -> UNEXECUTABLE_AT_THIS_SIZE |
| etf_book_ih_tail_ci | `scripts/etf_book_ih_tail_ci.py` | CURRENT | （一个都没有） | tail TAIL_BETA_IS_REAL / hedge HEDGE_NOT_MEASURABLE / dsharpe -0.023 [-0.101, 0.068] |
| etf_book_live_quote | `scripts/etf_book_live_quote.py` | CURRENT | behind, drift, changed | host=bm-c: etf_book_live_quote is bm-a's face -- honest no-op |
| etf_book_lookahead | `scripts/etf_book_lookahead_audit.py` | CURRENT | behind, moved, drift | CHECK OK: LOOKAHEAD_PRESENT · one-bar price 1.31 pp/yr · mark basis -0.32 pp/yr · 192 faces inherit it |
| etf_book_lookahead_write | `scripts/etf_book_lookahead_audit.py` | CURRENT | behind, moved, drift | {"mode": "refresh", "status": "REFRESH_NOOP", "face_bar": "2026-12-11", "upstream_bar": "2026-12-11", "ran": false, "fac |
| etf_book_lot_floor | `scripts/etf_book_lot_floor.py` | CURRENT | drift | 1,000,000 元账户上，15 个可测品种里有 9 个没法定大小——一手就已经超过账户的 30%（最大的一手是 TS 的 2,056,960 元；最小的是 588000 的 143 元） |
| etf_book_lot_ladder | `scripts/etf_book_lot_ladder.py` | CURRENT | drift, changed | {"evidence_cutoff": "2026-12-11", "verdict": "FRICTION_IS_FLAT", "qualifying_rungs": [20000, 50000, 100000, 300000, 1000 |
| etf_book_min_capital | `scripts/etf_book_min_capital.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-11 by this script (r?) |
| etf_book_open_slicing | `scripts/etf_book_open_slicing.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-11 by this script (r6307ce38620cffac) |
| etf_book_order | `scripts/etf_book_order.py` | CURRENT | behind, moved, advanced, drift, changed | price basis: repaired 165 flip prints on 156 symbols before any measurement |
| etf_book_order_card | `scripts/etf_book_order.py` | CURRENT | behind, moved, advanced, drift, changed | card-config ticket: 2026-12-11 / NAV 1,000,000 / 12 names / k=0.843 / cash 15.9% |
| etf_book_overnight_gap | `scripts/etf_book_overnight_gap.py` | CURRENT | behind, moved, drift, changed | no-op: face already priced on panel bar 2026-12-11 by this script (r5f1affefbf42194b) |
| etf_book_phase_atlas | `scripts/etf_book_phase_atlas.py` | CURRENT | moved, drift | CHECK OK: 12 cells re-derived from 280 rows; verdict=CONFIG_ORDER_WITHIN_PHASE_NOISE; spread 4.79pp vs band 6.73pp |
| etf_book_phase_atlas_write | `scripts/etf_book_phase_atlas.py` | CURRENT | moved, drift | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| etf_book_pre2020_write | `scripts/etf_book_pre2020.py` | CURRENT | behind, moved, drift | {"mode": "refresh", "status": "REFRESH_NOOP", "face_bar": "2026-12-11", "upstream_bar": "2026-12-11", "ran": false} |
| etf_book_preflight | `scripts/etf_book_preflight.py` | CURRENT | behind, drift | PREFLIGHT WARN_PASS rc=0 -> results\etf_book_preflight.json |
| etf_book_premium_leak_write | `scripts/etf_book_premium_leak.py` | CURRENT | drift | [run] verdict=PARTIAL  premium CNY 190.88 = 0.05% of the order / 0.02% of NAV |
| etf_book_production | `scripts/etf_book_production.py` | CURRENT | behind, moved, drift, changed | n5_base {'cagr': 0.1574, 'sharpe': 1.012, 'maxdd': -0.1577, 'vol': 0.1634, 'years': 6.94} |
| etf_book_registry | `scripts/etf_book_registry.py` | CURRENT | behind, moved, changed | ETF book faces: 5 registered, 5 live, 3 distinct config(s) -> multi-config |
| etf_book_restatement_shadow | `scripts/etf_book_restatement_shadow.py` | CURRENT | moved, changed | shadow on real products: bar 2026-12-10 published nav=1.45867879 ret=0.00242028 -> settled nav=1.46200113 ret=+0.0047034 |
| etf_book_return_regime | `scripts/etf_book_return_regime.py` | CURRENT | behind, moved, advanced, drift | cutoff 2026-12-11 / cash rate observed 1.968% -> today 1.075% (2026-12-11) / quote lag 0 bar(s) |
| etf_book_settle_audit | `scripts/etf_book_forward_settle_audit.py` | CURRENT | behind, moved, drift | VERDICT no_drift / ledger live / ledger re-derives clean / 22 published bar(s) restated after publication, 22 of them in |
| etf_book_shock_day | `scripts/etf_book_shock_day.py` | CURRENT | drift | wrote results\etf_book_shock_day.json (verdict BETA_MATCHED) |
| etf_book_size_rulers | `scripts/etf_book_size_rulers_decision.py` | CURRENT | behind, moved, drift | [check] 7 field(s) re-derived, 0 mismatch |
| etf_book_size_rulers_write | `scripts/etf_book_size_rulers_decision.py` | CURRENT | behind, moved, drift | panel: loading |
| etf_book_spanning | `scripts/etf_book_spanning.py` | CURRENT | drift | { |
| etf_book_underwater | `scripts/etf_book_underwater.py` | CURRENT | moved | { |
| etf_book_universe_lock | `scripts/etf_book_universe_lock.py` | CURRENT | behind, moved | CHECK OK: MIXED_ACROSS_PHASES (delta +0.14pp over 4 phases, control reproduces both published arms) |
| etf_book_universe_lock_write | `scripts/etf_book_universe_lock.py` | CURRENT | behind, moved | {"mode": "refresh", "status": "REFRESH_NOOP", "face_bar": "2026-12-11", "upstream_bar": "2026-12-11", "ran": false} |
| etf_book_volgate | `scripts/etf_book_volgate.py` | CURRENT | moved, drift | {"verdict": "REFUSE_AS_OVERLAY", "excess_pp": {"gate_long": -9.96, "gate_mid": -10.54, "gate_half": -4.99, "gate_long_x" |
| etf_book_width_audit | `scripts/etf_book_width_audit.py` | CURRENT | drift | n=5   CAGR 10.47%  Sharpe 1.300  DD  -5.89%  cash 55.1%  excess +7.74pp  turn 1.51 |
| etf_book_width_null_production | `scripts/etf_book_width_null_production.py` | CURRENT | （一个都没有） | real n=3 cagr=0.1495 |
| etf_book_width_positive_control | `scripts/etf_book_width_positive_control.py` | CURRENT | （一个都没有） | oracle n=3 cagr=4.4627 sharpe=4.446 |
| etf_equity_alpha | `scripts/etf_equity_alpha.py` | CURRENT | behind, moved, advanced, drift, changed | no-op: face already priced on panel bar 2026-12-11 by this script (rb1ab57459709b996) |
| etf_lowvol_book | `scripts/etf_lowvol_book.py` | CURRENT | behind, moved, changed | panel 5300 bars x 1659 symbols in 30.9s |
| etf_nobond_vt | `scripts/etf_nobond_vt.py` | CURRENT | moved | bond-free universe 1550 flips repaired 169 |
| etf_paper_signal | `scripts/etf_paper_signal.py` | CURRENT | drift | as_of 2026-12-11 nav 1.0 period_ret None vol 0.0958 scale 0.8351 |
| etf_pool_survival | `scripts/etf_pool_survival.py` | CURRENT | behind | etf_pool_survival: cutoff=2026-12-11 files=1725 sessions=5300 |
| etf_premium | `scripts/etf_premium_face.py` | CURRENT | behind, moved, drift, changed | fetch: no-op -- not a trading session (2026-12-13) |
| etf_premium_universe_audit | `scripts/etf_premium_universe_audit.py` | CURRENT | moved, drift | [check] CHECK OK sessions=24 latest=2026-12-11 n=1509 max=1670 decay=161 verdict=UNIVERSE_DECAY_IS_SELF_FEEDING |
| etf_premium_universe_audit_write | `scripts/etf_premium_universe_audit.py` | CURRENT | moved, drift | universe 24 sessions: 1670 -> 1509 (max 1670 @ 2026-11-20), decay 161 (9.64%) |
| etf_sign_cells | `scripts/etf_sign_cells.py` | CURRENT | behind, moved, changed | no-op: face already priced on panel bar 2026-12-11 by this script (rc4efac62d72dbfb7) |
| etf_sign_enum | `scripts/etf_sign_enum.py` | CURRENT | changed | panel 5300 bars x 1659 symbols loaded in 28.8s |
| etf_sign_pit | `scripts/etf_sign_pit.py` | CURRENT | drift, changed | { |
| etf_sign_pit_combo | `scripts/etf_sign_pit_combo.py` | CURRENT | behind, drift | no-op: face already priced on panel bar 2026-12-11 by this script (ra521df192dfd285c) |
| etf_sign_stability | `scripts/etf_sign_stability.py` | CURRENT | drift, changed | panel 5300 bars x 1659 symbols, cutoff 2026-12-11 (29.6s) |
| event_exec_gate | `scripts/event_exec_gate.py` | CURRENT | moved | fresh: panel_last_bar=2026-12-11 evidence_cutoff=2026-12-04 (page re-derived, no rebuild) |
| event_exec_gate_audit | `scripts/event_exec_gate.py` | CURRENT | moved | {"scanned": 4743, "claiming_admission": {"published": 5, "probe": 252}, "unpriced": {"published_trading": 0, "published_ |
| execution_admission_gap | `scripts/etf_book_execution_admission_gap.py` | CURRENT | （一个都没有） | verdict: EXECUTES_REFUSED_BOOK |
| face_consumer_census | `scripts/face_consumer_census.py` | CURRENT | （一个都没有） | faces=8638 undated=7463 ORPHAN=390 PROSE_ONLY=81 CODE_SINGLE=1121 CODE_MULTI=986 DATED_ORPHAN=753 |
| face_input_staleness | `Tools/face_input_staleness.py` | CURRENT | behind, moved | verdict=FRESH compared=3 stale=0 unreadable=0 -> results/face_input_staleness.json |
| floor_memory | `scripts/etf_book_floor_memory.py` | CURRENT | drift | CHECK_OK verdict=REJECT cells=20 |
| floor_memory_write | `scripts/etf_book_floor_memory.py` | CURRENT | drift | bond-free universe 1550 (flips repaired 169) floor_k=0.402137 |
| floor_provenance | `scripts/etf_book_floor_provenance.py` | CURRENT | behind, moved, drift, changed | CHECK_OK floor=0.402137 verdict=FLOOR_IS_A_BETA_RECIPROCAL window_pp=2.95 universe_pp=0.96 |
| floor_provenance_write | `scripts/etf_book_floor_provenance.py` | CURRENT | behind, moved, drift, changed | REFRESH_NOOP evidence_cutoff=2026-12-11 (0.0s) |
| floor_toll | `scripts/etf_book_floor_toll.py` | CURRENT | drift | [check] CHECK_OK  verdict=CONTINUOUS_EQUALS_DECISIONS  /dk/=0.0  price_of_obedience=0.56pp/yr |
| floor_toll_write | `scripts/etf_book_floor_toll.py` | CURRENT | drift | {"face": "etf_book_floor_toll", "verdict": "CONTINUOUS_EQUALS_DECISIONS", "control_ok": true, "control_gap": 0.0, "max_a |
| fund_premium | `scripts/update_fund_premium.py` | CURRENT | behind | no-op: weekend (NAV publishes on trading days only) |
| fund_statements | `scripts/update_fund_statements.py` | CURRENT | drift | no-op: panel complete: 87 periods x 3 faces cover latest statutory-complete 20260930 -> zero network |
| fundamental | `scripts/update_fundamental.py` | CURRENT | drift | snapshot fresh (6.5h < 24h) -> skip |
| futures_book_marks | `scripts/futures_book_marks.py` | CURRENT | behind, drift | futures_book_marks: verdict BOOK_MARKS_SUPPORTED / 0 unbacked mark(s) / CNY 0 |
| futures_overlay_fliprate | `scripts/futures_overlay_fliprate.py` | CURRENT | moved, changed | tsmom60 lookback=60 |
| futures_overlay_fliprate_paths | `scripts/futures_overlay_fliprate_paths.py` | CURRENT | moved | cells: full, is, oos, lag2, lag3, loo_AU, loo_IC, loo_IF, loo_IH, loo_IM, loo_RB, loo_SC, loo_T, loo_TF, loo_TS |
| futures_overlay_sweep | `scripts/futures_overlay_sweep.py` | CURRENT | （一个都没有） | tsmom60  window 2020-01-06..2026-12-11  bars 1681  corr 0.072 |
| futures_panel_gaps | `scripts/futures_panel_gaps.py` | CURRENT | moved, changed | verdict=SOURCE_SERVES_NONE_CONTROL_HELD |
| futures_panel_provenance | `scripts/futures_panel_provenance.py` | CURRENT | behind, moved, drift | panel data/futures_contracts cutoff 2026-12-11 / writer scripts/update_futures_contracts.py (every S6 chain pass (Tools/ |
| futures_tsmom_signal | `scripts/futures_tsmom_signal.py` | CURRENT | behind, moved, drift, changed | [tsmom] bar=2026-12-11 legs=10 gross=3.00 long=3/short=7/flat=0 stale=False |
| gpu_face | `Tools/gpu_face.py` | CURRENT | behind, drift | {"ack_after": 380, "ack_before": 380, "applied": ["gpu_face", "gpu_note", "gpu_face_ts", "gpu_util_pct", "gpu_free_mib", |
| grid_paper | `scripts/grid_paper.py` | CURRENT | （一个都没有） | grid paper: marks already at panel cutoff 2026-12-11 -- no-op (idempotent) |
| group_root_dialect_census | `scripts/group_root_dialect_census.py` | CURRENT | moved, drift, changed | [d11] shape A: 275 ps files / 0 hits / 275 unaffected |
| group_root_sweep | `scripts/group_root_sweep.py` | CURRENT | drift | group_root_sweep: PASS files=3172 hits=804 counts={'bare-root-literal': 2, 'deployment-root-literal': 2, 'exempt-resolve |
| half_year_provenance | `scripts/etf_book_half_year_provenance.py` | CURRENT | （一个都没有） | check PASS: 3 book(s), 0 problem(s) |
| half_year_provenance_write | `scripts/etf_book_half_year_provenance.py` | CURRENT | （一个都没有） | nobond_vt08_adopted: half of its 7-year net (+81.95pp) is supplied by 2025 +43.06pp, which is the newest FULL year (the  |
| idx_fut_basis | `scripts/idx_fut_basis.py` | CURRENT | drift | verdict=OPEN C1=True C2=True C3=True |
| idx_fut_basis_timing | `scripts/idx_fut_basis_timing.py` | CURRENT | behind, drift | {"verdict": "RULE", "passing": ["IF", "IC", "IH", "IM"], "out": "K:\\Fluxgroup\\FluxGroup\\quant\\bigmoney\\results\\idx |
| idx_fut_basis_wait | `scripts/idx_fut_basis_wait.py` | CURRENT | drift | {"pooled": "HOLD-ALWAYS", "waiting": ["IH"], "out": "K:\\Fluxgroup\\FluxGroup\\quant\\bigmoney\\results\\idx_fut_basis_w |
| idx_fut_carry_capital | `scripts/idx_fut_carry_capital.py` | CURRENT | moved, drift, changed | cash 1.319% (2026)  evidence_cutoff 2026-12-11 |
| idx_fut_carry_capital_ladder | `scripts/idx_fut_carry_capital_ladder.py` | CURRENT | （一个都没有） | IC: 1 lot = 94,999 CNY/yr (9.4999% of 1,000,000) / budget at 8% = 80,000 / readings 0/1/4 -> THE_RULER_DECIDES_THE_LOTS |
| idx_fut_carry_margin | `scripts/idx_fut_carry_margin.py` | CURRENT | moved, drift, changed | wrote K:\Fluxgroup\FluxGroup\quant\bigmoney\results\idx_fut_carry_margin.json |
| idx_fut_carry_open_capital | `scripts/idx_fut_carry_open_capital.py` | CURRENT | moved, changed | IC capital=1,000,000 short=187,485 first_rung=1,187,485 desk=4 executable=0 (WITHDRAWN) |
| idx_fut_carry_paper | `scripts/idx_fut_carry_paper.py` | CURRENT | behind, changed | idx_fut_carry_paper: 0 bar(s) appended |
| idx_fut_carry_risk | `scripts/idx_fut_carry_risk.py` | CURRENT | behind, moved, drift | carry risk: cutoff=2026-12-11 elapsed=39.1s candidates=['IC', 'IM'] |
| idx_fut_carry_sizing_spec | `scripts/idx_fut_carry_sizing_spec.py` | CURRENT | （一个都没有） | IC rule=0 lots (0.8421) state=BELOW_FIRST_RUNG ticket=4/OUT_OF_RULER first_rung=1,187,485 |
| idx_fut_contract_roll | `scripts/idx_fut_contract_roll.py` | CURRENT | behind, moved, changed | contract roll: cutoff=2026-12-11 recall_size=16.2 recall_cal=49.6 admitted=['IC', 'IF', 'IM'] -> K:\Fluxgroup\FluxGroup\ |
| idx_fut_desk_sheet | `scripts/idx_fut_desk_sheet.py` | CURRENT | behind, drift | wrote K:\Fluxgroup\FluxGroup\quant\bigmoney\results\idx_fut_desk_sheet.json (cutoff=2026-12-11 capital=1000000 candidate |
| idx_fut_leverage_washout | `scripts/idx_fut_leverage_washout.py` | CURRENT | drift, changed | wrote results\idx_fut_leverage_washout.json |
| idx_fut_real_nav | `scripts/idx_fut_real_nav.py` | CURRENT | moved | real-roll book: admitted gross=['IC', 'IF', 'IM'] net=['IC', 'IF', 'IM'] weakest breakeven=7.7bp (cutoff 2026-12-11) |
| idx_fut_roll_cost | `scripts/idx_fut_roll_cost.py` | CURRENT | drift, changed | roll cost: measured median {'IF': 19.843, 'IC': 30.792, 'IH': 21.071, 'IM': 28.232} / admitted floor=['IC', 'IF', 'IM']  |
| idx_fut_roll_gap | `scripts/idx_fut_roll_gap.py` | CURRENT | moved, drift | { |
| json_face_guard | `Tools/json_face_guard.py` | CURRENT | behind, drift | {"scope": "results", "checked": 11231, "clean": 11227, "verdict": "CLEAN"} |
| ladder_face | `Tools/fill_ladder.py` | CURRENT | drift, changed | [ladder-face] ready=0 floor=3 / catalog 23 rows: spent 22 / blocked 1 / lane_foreign 0 / available 0 -> EXHAUSTED_NO_LAW |
| ladder_write | `Tools/fill_ladder.py` | CURRENT | drift, changed | [ladder] machine=bm-c compatible_ready=0 floor=3 |
| ladderdropcarrier | `scripts/e39_panel_census.py` | CURRENT | behind, moved, advanced, drift, changed | {"leg": "tilt3ladderdropcarrier", "file": "results\\e43_tilt_4member\\LADDERDROPCARRIER-20261027.json", "verdict": "revi |
| lane_ownership_declaration | `scripts/lane_ownership_declaration.py` | CURRENT | moved, drift, changed | lane ownership declaration -> docs\lane_ownership\DECLARATION-2026-12-13.md |
| lane_roster_disk_audit | `scripts/lane_roster_disk_audit.py` | CURRENT | behind | lanes=9 defects=['astock_daily'] cutoff=2026-12-11 |
| lane_roster_disk_audit_pre_page | `scripts/lane_roster_disk_audit.py` | CURRENT | behind | lanes=9 defects=['astock_daily'] cutoff=2026-12-11 |
| lane_silence | `scripts/lane_silence_audit.py` | CURRENT | behind, drift | lane_silence[bm-c] SILENT_GAP rounds=191/410 median_gap=6.0min longest=2026-12-12T22:00..2026-12-13T11:00 (gap 771.0..78 |
| live_size_provenance | `scripts/etf_book_live_size_provenance.py` | CURRENT | （一个都没有） | ok   ticket file matches the newest on disk |
| live_size_provenance_write | `scripts/etf_book_live_size_provenance.py` | CURRENT | （一个都没有） | panel: loading |
| machine_health_face | `Tools/machine_health_face.py` | CURRENT | drift | machine-health: OK machines=3 dropped_junk=0 fields=8/8 bm-a,bm-b,bm-c |
| machine_health_write | `Tools/machine_health_face.py` | CURRENT | drift | machine-health: rebuilt 3 entries (was=ok) kept=- gaps=- |
| market_clock | `scripts/market_clock_call.py` | CURRENT | behind, moved, changed | call written: K:\Fluxgroup\FluxGroup\quant\bigmoney\results\market_clock\CALL-2026-12-11.md cell=RED_COOL sleeves=1 acti |
| market_regime | `scripts/market_regime.py` | CURRENT | drift, changed | regime state -> K:\Fluxgroup\FluxGroup\quant\bigmoney\results\regime_state.json |
| marks_capture | `scripts/update_intraday_marks.py` | CURRENT | moved | intraday_marks: no-op (outside trading window, 19:05) |
| marks_coverage | `scripts/marks_coverage.py` | CURRENT | drift | marks_coverage: holes=21 captured 30/51 closed days (58.82%), pending 0, last captured 2026-12-11 -> K:\Fluxgroup\FluxGr |
| minute_feed | `scripts/update_minute_feed.py` | CURRENT | behind, drift | update_minute_feed: non-workday -- no-op |
| open_gap | `scripts/etf_book_open_gap.py` | CURRENT | （一个都没有） | [PASS] C1 verdict matches |
| open_gap_write | `scripts/etf_book_open_gap.py` | CURRENT | （一个都没有） | { |
| page_repeat_guard | `Tools/page_repeat_guard.py` | CURRENT | （一个都没有） | [repeat] 4 face(s) scanned, 0 repeated sentence(s) |
| paper_cash_value | `scripts/paper_cash_value.py` | CURRENT | moved, drift, changed | 六员共 4,110,615 元现金（占权益 69.0%）在模型里按 0 计息；按桌面已发布的 GC001 daily roll 车 1.7646%/年折算约 72,536 元/年。 |
| paper_equity_recheck | `scripts/paper_equity_recheck.py` | CURRENT | behind, moved, advanced, drift | paper_equity_recheck: verdict=PASS traders=6 total_equity=5954114.11 problems=0 price_lags=0 unverified=0 reader_stale=0 |
| partial_year_caliber | `scripts/etf_book_partial_year_caliber.py` | CURRENT | moved, changed | [caliber] 26 books  A={'CAPACITY_LIMITED': 1, 'CONDITIONAL': 14, 'ADMIT': 7, 'REFUSE': 4} P={'CAPACITY_LIMITED': 1, 'CON |
| permission_vs_size | `scripts/etf_book_permission_vs_size.py` | CURRENT | moved, drift | CHECK OK: permission=ADMIT lot=TRADABLE_AT_1000000 verdict=SIZE_IS_THE_ONLY_KNOB rows=5 |
| permission_vs_size_write | `scripts/etf_book_permission_vs_size.py` | CURRENT | moved, drift | {"face": "etf_book_permission_vs_size", "verdict": "SIZE_IS_THE_ONLY_KNOB", "permission": "ADMIT", "lot": "TRADABLE_AT_1 |
| phase_depth | `scripts/etf_book_phase_depth.py` | CURRENT | moved | CHECK OK: 3 arms re-derived from 120 rows; trends SAMPLING_IS_NOT_THE_LIMIT |
| phase_depth_write | `scripts/etf_book_phase_depth.py` | CURRENT | moved | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| phase_stub | `scripts/etf_book_phase_stub.py` | CURRENT | moved, changed | CHECK OK: 3 arms re-derived from 120 rows; words STUB_IS_THE_SPREAD |
| phase_stub_write | `scripts/etf_book_phase_stub.py` | CURRENT | moved, changed | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| positions_ledger_write | `scripts/etf_book_positions.py` | CURRENT | behind, moved, drift, changed | verdict=PRINTED_ROWS_REBUILD_THE_BOOK unexplained_cny=0 rows=0 ledger=kept base_gap_cny=0.0 |
| positions_unpriced_bar | `scripts/etf_book_positions_unpriced_repro.py` | CURRENT | （一个都没有） | { |
| premium_choice | `scripts/etf_book_premium_choice.py` | CURRENT | behind, moved, drift, changed | {"ok": true, "problems": [], "verdict": "UNPRICED", "moved_inputs": [], "tenure_windows": 1.5799, "re_derived_from_input |
| premium_choice_write | `scripts/etf_book_premium_choice.py` | CURRENT | behind, moved, drift, changed | premium_choice: INPUTS_CHANGED key=b77a10fbeac87fa6 -- rebuilding |
| premium_forward | `scripts/etf_book_premium_forward.py` | CURRENT | behind, moved, drift, changed | OK: published face re-derives from premium_history.csv (3 horizons, 5 legs each, verdict HIGH_PREMIUM_PAYS) |
| premium_forward_write | `scripts/etf_book_premium_forward.py` | CURRENT | behind, moved, drift, changed | sample: 3600c87ce854 (5 legs) already on the ledger |
| premium_leak | `scripts/etf_book_premium_leak.py` | CURRENT | drift | [check] CHECK_OK verdict=PARTIAL premium=CNY 190.88 (0.05% of the order) names>=95.0 pctile: - |
| premium_percentile | `scripts/etf_book_premium_percentile.py` | CURRENT | behind, moved, drift, changed | check: OK (5 legs, 6579 observations) |
| premium_percentile_write | `scripts/etf_book_premium_percentile.py` | CURRENT | behind, moved, drift, changed | history: union -- 4653 published row(s) this build could not see are kept |
| premium_persistence | `scripts/etf_book_premium_persistence.py` | CURRENT | behind, drift | [persistence] CHECK_OK verdict=TODAYS_PREMIUM_IS_A_CONVENTION (1 leg(s) (512040) move more when the NAV stamp shifts tha |
| premium_persistence_write | `scripts/etf_book_premium_persistence.py` | CURRENT | behind, drift | [persistence] TODAYS_PREMIUM_IS_A_CONVENTION -- 1 leg(s) (512040) move more when the NAV stamp shifts than the premium t |
| premium_session_delta | `scripts/etf_premium_session_delta.py` | CURRENT | moved, drift, changed | CHECK_OK rows=3 sessions=2026-12-10,2026-12-11 verdict=PREMIUM_FLAT total_delta=90.83 excluded=0/0 |
| premium_session_delta_write | `scripts/etf_premium_session_delta.py` | CURRENT | moved, drift, changed | WROTE PREMIUM-SESSION-DELTA.json sessions=2026-12-10,2026-12-11 verdict=PREMIUM_FLAT total_delta=90.83 |
| premium_subscription | `scripts/etf_book_premium_subscription.py` | CURRENT | behind, moved, advanced, changed | check OK |
| premium_subscription_write | `scripts/etf_book_premium_subscription.py` | CURRENT | behind, moved, advanced, changed | rebuild: leg 159209: published None, its price panel ends 2026-12-11 |
| punctuality | `scripts/etf_book_punctuality.py` | CURRENT | behind, moved, drift | PASS control_replays_the_engine |
| punctuality_write | `scripts/etf_book_punctuality.py` | CURRENT | behind, moved, drift | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| py_watermark | `scripts/py_watermark.py` | CURRENT | changed | {"ts": "2026-12-13 18:35:50", "epoch": 1797158144.0, "machine": "bm-c", "cpu_total_pct": 30.0, "cores": 32, "py_cpu_pct" |
| reader_text_audit | `scripts/reader_text_audit.py` | CURRENT | drift | files 16926  hits 1135  verdict PASS |
| rebal_adoption | `scripts/etf_book_rebal_adoption.py` | CURRENT | behind, moved, drift | [check] CHECK_OK  verdict=PHASE_DEPENDENT  cells=20  phases=5  pass_share_10bp=0.40 |
| rebal_adoption_write | `scripts/etf_book_rebal_adoption.py` | CURRENT | behind, moved, drift | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| rebalance_permission | `scripts/etf_book_rebalance_permission.py` | CURRENT | drift, changed | [check] 6/6 OK |
| rebalance_permission_write | `scripts/etf_book_rebalance_permission.py` | CURRENT | drift, changed | { |
| refusal_caliber_adoption | `scripts/etf_book_admission_refusal_caliber_adoption.py` | CURRENT | changed | check OK: verdict=ADOPT derived from 5 conditions |
| refusal_caliber_adoption_write | `scripts/etf_book_admission_refusal_caliber_adoption.py` | CURRENT | changed | adoption: ADOPT reason_after=years_for_half failing=- books=6 cells=22 identity_max=0.0 |
| regime_cap_vs_book | `scripts/regime_cap_vs_book.py` | CURRENT | behind, moved, drift, changed | 市场状态 RED 把新增风险的股票敞口压在上限 20%。（账户文件里另写着 20%（paper_engine），那是另一条规则——风配3 R-配3（跌破 MA250 且自 250 日高点回撤≥20% 才压到 20%）——不是同一顶帽子的矛盾 |
| regime_dualarm | `scripts/regime_gate_dualarm.py` | CURRENT | （一个都没有） | regime_gate_dualarm: not lane owner (bm-b), honest no-op |
| regime_thermo | `scripts/regime_thermo_build.py` | CURRENT | （一个都没有） | regime_thermo_build: Money02 bars panel absent on this machine -- stdout-only honest no-op |
| rev_osc_export | `scripts/rev_osc_signal_export.py` | CURRENT | drift, changed | rev_osc_signal_export: lane guard (owner=bm-b, this=bm-c) -- stdout-only honest no-op |
| reviewwindowcross | `scripts/e39_panel_census.py` | CURRENT | behind, moved, advanced, drift, changed | {"leg": "reviewwindowcross", "file": "results\\reviewwindow_cross\\REVIEWWINDOWCROSS-20261211.json", "verdict": "no_outs |
| reviewwindowfloor | `scripts/e39_panel_census.py` | CURRENT | behind, moved, advanced, drift, changed | {"leg": "reviewwindowfloor", "file": "results\\reviewwindow_floor\\REVIEWWINDOWFLOOR-20261211.json", "verdict": "negativ |
| ruler_election | `scripts/etf_book_admission_ruler_election.py` | CURRENT | drift, changed | check OK / elected years_for_half / witness REFUSE / floor {'effective_years': 3, 'years_for_half': 5} / refusals surviv |
| ruler_election_write | `scripts/etf_book_admission_ruler_election.py` | CURRENT | drift, changed | election: years_for_half / survived the fixture disqualification and answered 8/8 fixtures correctly |
| scorecard | `scripts/strategy_scorecard.py` | CURRENT | drift, changed | lane_io single-writer guard: results/strategy_scorecard.json host=bm-a heartbeat stale 35923min -> stale-takeover derive |
| scorecard_daily | `scripts/daily_scorecard.py` | CURRENT | （一个都没有） | lane_io single-writer guard: results/daily_scorecard.json host=bm-a heartbeat stale 35952min -> stale-takeover derive by |
| sizing_prereg | `scripts/etf_book_sizing_prereg.py` | CURRENT | behind, moved, drift, changed | CHECK PREREG_PINNED @ 2026-12-11 :: the floor is signed by a 306-bar window and the reading carries 12.12pp of its own k |
| sizing_prereg_write | `scripts/etf_book_sizing_prereg.py` | CURRENT | behind, moved, drift, changed | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| smoke_red_triage | `scripts/smoke_red_triage.py` | CURRENT | behind, moved, drift | smoke red triage: 0 red of 965 legs (face ts 2026-12-13T14:09:13) |
| supply_calendar | `scripts/supply_calendar_face.py` | CURRENT | changed | supply_calendar_face: no candidate passes its calendar (4 refused): nobond_vt08_adopted: UNADJUDICABLE_PHASE via Y4_top2 |
| supply_calendar_refresh | `scripts/supply_calendar_face.py` | CURRENT | changed | supply_calendar_face: no candidate passes its calendar (4 refused): nobond_vt08_adopted: UNADJUDICABLE_PHASE via Y4_top2 |
| supply_candidates | `scripts/supply_candidate_face.py` | CURRENT | moved, drift, changed | supply_candidate_face: AGENDA_DEBT ready=0 startable=0 shortfall=3 |
| supply_gate_decision | `scripts/etf_book_supply_gate_decision.py` | CURRENT | moved, drift | [supply_gate_decision] CALIBER_IRRELEVANT_TO_MONEY  executed=nobond_vt08_adopted class=INVARIANT  gifts=3  floored=0  0. |
| system_v1 | `scripts/system_v1_paper.py` | CURRENT | behind, changed | system_v1_paper: lane guard (owner=bm-a, this=bm-c) -- stdout-only honest no-op |
| t24_paper | `scripts/t24_prospect_paper.py` | CURRENT | drift | lane_io single-writer guard: results/prospect_paper/* host=bm-a heartbeat stale 35952min -> stale-takeover derive by bm- |
| t24_promote | `scripts/t24_prospect_promotion.py` | CURRENT | （一个都没有） | lane_io single-writer guard: results/prospect_promotion/* host=bm-a heartbeat stale 35952min -> stale-takeover derive by |
| t35_export | `scripts/t35_paper_export.py` | CURRENT | changed | lane_io single-writer guard: results/paper_export/* host=bm-a heartbeat stale 35952min -> stale-takeover derive by bm-c  |
| t35_open_fill_verify | `scripts/t35_open_fill_verify.py` | CURRENT | （一个都没有） | lane_io single-writer guard: results/t35_open_fill_verify.json host=bm-a heartbeat stale 35952min -> stale-takeover deri |
| ths_panel | `scripts/update_ths_panel.py` | CURRENT | moved, drift, changed | no-op: daily 2026-12-11.csv already collected (same-day idempotent) -> zero network |
| token_meter | `scripts/token_meter.py` | CURRENT | （一个都没有） | saved: K:\Fluxgroup\FluxGroup\quant\bigmoney\results\token_usage.json |
| treasury_curve_mask_audit | `scripts/treasury_curve_mask_audit.py` | CURRENT | drift | rendered K:\Fluxgroup\FluxGroup\quant\bigmoney\research\TREASURY_CURVE_MASK_AUDIT.md |
| treasury_curve_spread | `scripts/treasury_curve_spread.py` | CURRENT | （一个都没有） | { |
| tree_shrink | `Tools/tree_shrink_guard.py` | CURRENT | behind, drift | tree-shrink guard CLEAN: 20 commit(s) in K:\Fluxgroup\FluxGroup\quant\bigmoney, tip has 39060 file(s), no unrepaired los |
| tree_shrink_gates | `Tools/tree_shrink_guard.py` | CURRENT | behind, drift | tree-shrink gates wired: bigmoney pre-push installed+matches source, canonical gate 4 tokens present / group gate presen |
| tree_shrink_group | `Tools/tree_shrink_guard.py` | CURRENT | behind, drift | tree-shrink guard CLEAN: group origin/main @ K:\Fluxgroup\FluxGroup, 8 commit(s), tip 10737 file(s) |
| update_astock_daily | `scripts/update_astock_daily.py` | CURRENT | behind, moved | TAKEOVER: declared stale takeover of bm-b lane by bm-c -- owner bm-b silent 1062.0h >= 120min |
| update_daily | `scripts/update_daily.py` | CURRENT | behind, drift, changed | === Bigmoney daily update 2026-12-13 18:35:50 === |
| update_etf_daily | `scripts/update_etf_daily.py` | CURRENT | behind, moved, drift, changed | TAKEOVER: declared stale takeover of bm-b lane by bm-c -- owner bm-b silent 1062.0h >= 120min |
| update_etf_wide | `scripts/update_etf_wide.py` | CURRENT | behind, moved, drift | { |
| update_etf_wide_quote | `scripts/update_etf_wide.py` | CURRENT | behind, moved, drift | { |
| update_futures | `scripts/update_futures.py` | CURRENT | behind, drift | TAKEOVER: declared stale takeover of bm-a's futures lane by bm-c -- owner bm-a silent 598.7h >= 120min / rows land in th |
| update_futures_contracts | `scripts/update_futures_contracts.py` | CURRENT | advanced | {"verdict": "ALREADY_CURRENT", "panel_max_before": "2026-12-11", "panel_max_after": "2026-12-11", "live": ["IC2612", "IF |
| update_heat | `scripts/update_heat.py` | CURRENT | moved, advanced, drift | TAKEOVER: declared stale takeover of bm-a's heat lane by bm-c -- owner bm-a heartbeat silent 598.7h >= 120min / rows lan |
| update_index_daily | `scripts/update_index_daily.py` | CURRENT | behind, drift | index_daily: no-op (all 4 codes cover 2026-12-11) |
| update_lhb | `scripts/update_lhb.py` | CURRENT | behind, moved, changed | TAKEOVER: declared stale takeover of bm-a's lhb lane by bm-c -- owner bm-a silent 598.7h >= 120min / rows land in this m |
| update_lhb_inst | `scripts/update_lhb_inst.py` | CURRENT | drift | lhb_inst: no-op (cutoff 2026-12-11 == expected 2026-12-11) |
| update_moneyflow | `scripts/update_moneyflow.py` | CURRENT | behind, moved, drift, changed | spawned detached rank pass: rank stamp 2026-11-20 lags expected 2026-12-11 |
| update_options | `scripts/update_options.py` | CURRENT | behind | [RETIRED] update_options: options face closed per O-20261009-1105 (consumer audit: historical wave-2 batch only, zero fo |
| update_repo | `scripts/update_repo.py` | CURRENT | behind, drift | TAKEOVER: declared stale takeover of bm-a repo-rates lane by bm-c -- owner bm-a heartbeat silent 598.8h >= 120min |
| update_sina_mf | `scripts/update_sina_mf.py` | CURRENT | drift, changed | no-op: panel cutoff 2026-11-24 within 20 trading days of 2026-12-11 (rolling 250td window keeps it gapless) -> zero netw |
| update_zt_pool | `scripts/update_zt_pool.py` | CURRENT | drift | no-op: panel covers all bar-landed trading days |
| vt_ladder | `scripts/etf_book_vt_ladder.py` | CURRENT | moved, drift | REFRESH_NOOP evidence_cutoff=2026-12-11 (the panel has not moved) |
| vt_ladder_check | `scripts/etf_book_vt_ladder.py` | CURRENT | moved, drift | CHECK_OK rungs=7 answer=LADDER_HAS_RUNG |
| vt_phases | `scripts/etf_book_vt_phases.py` | CURRENT | moved, changed | NO-OP panel has not moved past 2026-12-11 since the face was priced (pid 142872) |
| vt_phases_check | `scripts/etf_book_vt_phases.py` | CURRENT | moved, changed | CHECK_OK books=7 answer=NO_RUNG_SURVIVES |
| weight_provenance | `scripts/etf_book_weight_provenance.py` | CURRENT | behind, moved | PASS C1 case rules echo the frozen constants |
| weight_provenance_write | `scripts/etf_book_weight_provenance.py` | CURRENT | behind, moved | REFRESH_NOOP asof=2026-12-11 (the panel has not moved) |
| y4_denominator | `scripts/etf_book_y4_denominator.py` | CURRENT | moved | CHECK OK: 40 phases x 3 denominators reproduce; source sha pinned; page block byte-identical |
| y4_denominator_refresh | `scripts/etf_book_y4_denominator.py` | CURRENT | moved | CHECK OK: 40 phases x 3 denominators reproduce; source sha pinned; page block byte-identical |
| year_line_reach | `scripts/etf_book_year_line_reach.py` | CURRENT | moved | CHECK OK (12 cells, verdict REACHED_IN_SHAPE_NOT_IN_CAPACITY) |
| year_line_reach_write | `scripts/etf_book_year_line_reach.py` | CURRENT | moved | [cell] N3_R10_10bp cagr=11.08 top2=0.67967 |

## 这张面不回答什么

- 它不判这些面算得对不对：`CURRENT` 只说明此刻是绿的。

- 它不替你决定「该给哪条腿补写者」：`STALE_UNPAYABLE` 只说明这条腿的检查已经会描述上游移动，缺的是一条 `run` 命令；`SILENT_FREEZE` 连词都没有。

- 一次被预算截断的扫是 `INCOMPLETE_SWEEP`，红名单只覆盖已探子集（进度在 `results/_checkonly_audit_progress.json`，重跑同一条命令继续）。

复现：`python scripts\chain_contract_checkonly_audit.py run`（可续跑，约 0.1s）；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。

