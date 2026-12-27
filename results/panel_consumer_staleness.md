<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-27T15:58:53
- evidence_cutoff (daily lane tail): 2026-12-25 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:4**

## Coverage

| consumers that import the panel | 293 |
|---|---|
| ... and expose a `check` | 157 |
| ... answered | 146 |
| ... with no `check` to ask | 136 |
| elapsed | 148.4s |

## Buckets

- **ok**: 105
- **stale**: 37
- **timeout**: 11
- **unlabeled**: 4

### Needs a re-derive (rc3 + STALE/face missing) -- 37

- `scripts/bench_cash_window_sensitivity.py` rc=1 44.8s chain-named=no -- - STALE: face is priced on 2026-12-09, panel now ends 2026-12-25
- `scripts/book_mix_resid_etf.py` rc=3 0.2s chain-named=yes -- STALE: etf book moved 2026-12-11 -> 2026-12-25
- `scripts/capacity_caveat_drift_audit.py` rc=0 0.1s chain-named=yes -- CHECK OK verdict=CAVEAT_IS_STALE_THE_BODY_IS_RIGHT A=60/60 B=60/60 cutoff=2026-12-25
- `scripts/capital_two_legs_risk.py` rc=1 0.9s chain-named=yes -- STALE: inputs moved since this face was built (rebuild with `run`): {"etf_book": ["2026-12-18", "2026-12-25"]}
- `scripts/daily_twin_agreement_census.py` rc=3 0.8s chain-named=no -- STALE 159901 AGREE_OVERLAP/1680 bars -> AGREE_OVERLAP/1692 bars ; 159915 AGREE_OVERLAP/1680 bars -> AGREE_OVERLAP/1692 bars ; 159919 AGREE_OVERLAP/1681 bars -> AGREE_OVERLAP/1693 bars ; 159920 AGREE_O
- `scripts/defensive_ruler_flip_subperiods.py` rc=3 0.9s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_2026_recurrence.py` rc=2 0.9s chain-named=yes -- STALE: face cutoff 2026-12-11 behind panel bar 2026-12-25 (the chain pays the refresh on this word)
- `scripts/etf_book_admit_cost_ladder.py` rc=3 0.9s chain-named=yes -- [check] PROBLEMS | verdict=PASS_IS_A_COST_ASSUMPTION | n_arms=4 survivors_20bp=[] | problems=["STALE a quoted face moved: stored {'published_arms': '43b1534b6d35ec3ae16bfdd4b6489545b8753f81cf0fb50fb70
- `scripts/etf_book_benchmark_caliber.py` rc=3 0.9s chain-named=yes -- STALE face cutoff 2026-12-11 behind the production card's bar 2026-12-25 -- rerun `run`
- `scripts/etf_book_cap_weight_path.py` rc=3 44.2s chain-named=no -- STALE: panel bar 2026-12-25 is newer than the face's cutoff 2026-12-10 -- re-derive before quoting it
- `scripts/etf_book_capacity_at_question.py` rc=3 1.0s chain-named=yes -- STALE upstream face cutoff 2026-12-25 != this face 2026-12-11 -- re-run
- `scripts/etf_book_capacity_production_fills.py` rc=3 1.1s chain-named=yes -- CHECK STALE: STALE face cutoff 2026-12-18 is older than the panel's last bar 2026-12-25; STALE input results/etf_nobond_vt.json moved (1bdccea0df71194b -> 46552c1f40cfab42)
- `scripts/etf_book_capacity_ruler_matrix.py` rc=3 1.0s chain-named=yes -- CHECK STALE: STALE face cutoff 2026-12-18 is older than the panel's last bar 2026-12-25; STALE input results/etf_book_capacity_rule.json moved (e67ab2f799ca9293 -> 46ff1b128b05f5ef)
- `scripts/etf_book_concentration_levers.py` rc=1 1.1s chain-named=yes -- [check] DRIFT STALE the quoted receipt moved: published 11.39 -> 11.3500
- `scripts/etf_book_curve_publish.py` rc=3 0.1s chain-named=yes -- STALE: published face results/etf_nobond_vt.json moved under this curve
- `scripts/etf_book_delivery_arm_excess.py` rc=2 1.2s chain-named=yes -- STALE face cutoff 2026-12-11 is older than the panel's last bar 2026-12-25
- `scripts/etf_book_entry_window_yield.py` rc=1 1.0s chain-named=no -- - STALE: face cutoff 2026-12-09 != panel last bar 2026-12-25
- `scripts/etf_book_free_day_leverage.py` rc=3 1.0s chain-named=yes -- STALE face cutoff 2026-12-11 behind the production card's bar 2026-12-25 -- rerun `run`
- `scripts/etf_book_instrument_concentration.py` rc=1 1.0s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (a081cce6e93be8e5 -> 46552c1f40cfab42)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.1s chain-named=no -- STALE newest ticket moved: TICKET-2026-12-09.json -> TICKET-2026-12-25.json
- `scripts/etf_book_lag_yearbook.py` rc=3 1.0s chain-named=yes -- STALE face cutoff 2026-12-11 behind the production card's bar 2026-12-25 -- rerun `run`
- `scripts/etf_book_losing_odds.py` rc=3 1.0s chain-named=no -- STALE face priced bar 2026-12-09, results/etf_nobond_vt.json carries 2026-12-25 -- re-derive, this face is behind the panel it is built on
- `scripts/etf_book_name_leave_one_out.py` rc=0 0.9s chain-named=no -- STALE: face priced on 2026-12-08, panel tail is 2026-12-25 -- run this writer
- `scripts/etf_book_rebal_capacity.py` rc=1 40.3s chain-named=no -- - STALE: face priced 2026-12-10, panel ends 2026-12-25
- `scripts/etf_book_survivorship_probe.py` rc=3 43.7s chain-named=no -- check: STALE -- this face priced panel bar 2026-12-10, the panel is on 2026-12-25
- `scripts/etf_book_top5_pricing.py` rc=3 1.0s chain-named=yes -- CHECK STALE: STALE face cutoff 2026-12-18 is older than the panel's last bar 2026-12-25
- `scripts/etf_book_universe_leg_impact.py` rc=3 1.0s chain-named=no -- STALE: panel 2026-12-09 behind daily lane 2026-12-25 -- re-run derive()
- `scripts/etf_book_voltarget_dial.py` rc=3 1.0s chain-named=yes -- CHECK STALE: STALE face cutoff 2026-12-18 is older than the panel's last bar 2026-12-25; STALE input results/etf_nobond_vt.json moved (1bdccea0df71194b -> 46552c1f40cfab42)
- `scripts/etf_book_width_gate_headroom.py` rc=3 0.9s chain-named=yes -- CHECK STALE: STALE input data/repo_daily/GC001.csv moved (b2617b06237bb51a -> 44ce3f93e9844209); STALE input results/etf_nobond_vt.json moved (1bdccea0df71194b -> 46552c1f40cfab42)
- `scripts/etf_book_width_impact_toll.py` rc=1 0.9s chain-named=no -- CHECK FAILED: ladder toll moved (STALE); rung-3 ticket moved (STALE); cutoff vs ladder face
- `scripts/etf_book_width_vol_tradeoff.py` rc=3 0.9s chain-named=yes -- CHECK STALE: STALE face cutoff 2026-12-18 is older than the panel's last bar 2026-12-25
- `scripts/etf_class_label_audit.py` rc=3 0.9s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_factor_family_scan.py` rc=2 0.9s chain-named=yes -- STALE: published baseline advanced (2026-12-11 -> 2026-12-25)
- `scripts/etf_paper_marks.py` rc=3 0.7s chain-named=no -- STALE ledger bytes moved since this face was written (655c0baed021 -> 6d8dd9cdc2d4)
- `scripts/etf_robust_grid_books.py` rc=0 0.9s chain-named=no -- STALE_PANEL: worst |mine - published| = 0.0620 > 0.002 -- the published grid was built on an earlier panel; this face re-ran on the live one. Cost arithmetic is verified from the drops instead (see a)
- `scripts/live_picks_tradability_audit.py` rc=3 2.1s chain-named=no -- STALE: cutoff 2026-12-09 -> 2026-12-25
- `scripts/rebalance_day_funding.py` rc=3 0.8s chain-named=yes -- STALE rebalance_day_funding: rate panel reached 2026-12-25, face priced through 2026-11-12; book panel reached 2026-12-25, face priced through 2026-11-12

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 4

- `scripts/daily_panel_dedupe_census.py` rc=1 2.6s chain-named=no -- consumers.counts published={'MENTIONS_ONLY': 1179, 'SINGLE_FILE': 94, 'GLOB_DEDUPES': 5, 'GLOB_NO_DEDUPE': 44, 'PER_FILE_WRITER': 20} fresh={'MENTIONS_ONLY': 1213, 'SINGLE_FILE': 107, 'GLOB_DEDUPES': 
- `scripts/etf_book_bootstrap_ci.py` rc=3 0.9s chain-named=no -- - sharpe does not match the reference face at the same cutoff
- `scripts/etf_book_dca_money_weighted.py` rc=1 1.1s chain-named=no -- check FAILED: book cagr 10.35 != published lag1 10.29 (tol 0.05pp)
- `scripts/etf_book_universe_leg_audit.py` rc=3 10.2s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sh512970': '2026-12-02', 'sz159336': '2026-12-07'} -> {'sh512390': '2026-09-

### No answer inside the budget -- 11

- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_fill_feasibility.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_floor.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_ladder.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_live5_capacity_quantiles.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
