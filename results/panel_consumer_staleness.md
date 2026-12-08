<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-08T11:56:00
- evidence_cutoff (daily lane tail): 2026-12-07 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:2**

## Coverage

| consumers that import the panel | 248 |
|---|---|
| ... and expose a `check` | 113 |
| ... answered | 104 |
| ... with no `check` to ask | 135 |
| elapsed | 103.5s |

## Buckets

- **ok**: 83
- **stale**: 19
- **timeout**: 9
- **unlabeled**: 2

### Needs a re-derive (rc3 + STALE/face missing) -- 19

- `scripts/bench_cash_window_sensitivity.py` rc=3 41.6s chain-named=no -- STALE
- `scripts/book_mix_resid_etf.py` rc=3 0.2s chain-named=yes -- STALE: etf book moved 2026-12-04 -> 2026-12-07
- `scripts/daily_twin_agreement_census.py` rc=3 0.9s chain-named=no -- STALE 159901 AGREE_OVERLAP/1677 bars -> AGREE_OVERLAP/1678 bars ; 159915 AGREE_OVERLAP/1677 bars -> AGREE_OVERLAP/1678 bars ; 159919 AGREE_OVERLAP/1678 bars -> AGREE_OVERLAP/1679 bars ; 159920 AGREE_O
- `scripts/defensive_ruler_flip_subperiods.py` rc=3 1.0s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_admit_cost_ladder.py` rc=3 1.0s chain-named=yes -- [check] PROBLEMS | verdict=NO_ARMS_PRICED | n_arms=0 survivors_20bp=[] | problems=["STALE a quoted face moved: stored {'published_arms': '546ccb8e6136edffabccaca52020f30ab19fc8ea46387b19e7bf1f2c2e4a41
- `scripts/etf_book_benchmark_caliber.py` rc=3 1.0s chain-named=yes -- STALE face cutoff 2026-12-04 behind the production card's bar 2026-12-07 -- rerun `run`
- `scripts/etf_book_bootstrap_ci.py` rc=3 1.0s chain-named=no -- - cagr drifted but the reference cutoff 2026-12-02 != face cutoff 2026-12-03 (STALE upstream, not a hand edit)
- `scripts/etf_book_concentration_levers.py` rc=1 0.9s chain-named=yes -- [check] DRIFT STALE the quoted receipt moved: published 11.48 -> 11.3200
- `scripts/etf_book_curve_publish.py` rc=3 0.2s chain-named=yes -- STALE: published face results/etf_nobond_vt.json moved under this curve
- `scripts/etf_book_entry_window_yield.py` rc=1 1.0s chain-named=no -- - STALE: face cutoff 2026-11-27 != panel last bar 2026-12-07
- `scripts/etf_book_free_day_leverage.py` rc=3 1.0s chain-named=yes -- STALE face cutoff 2026-12-04 behind the production card's bar 2026-12-07 -- rerun `run`
- `scripts/etf_book_instrument_concentration.py` rc=1 1.0s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (e719648703faf1b0 -> c16ef44cf292deff)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.1s chain-named=no -- STALE newest ticket moved: TICKET-2026-11-24.json -> TICKET-2026-12-07.json
- `scripts/etf_book_lag_yearbook.py` rc=3 1.0s chain-named=yes -- STALE face cutoff 2026-12-04 behind the production card's bar 2026-12-07 -- rerun `run`
- `scripts/etf_book_losing_odds.py` rc=3 1.0s chain-named=no -- STALE face priced bar 2026-12-02, results/etf_nobond_vt.json carries 2026-12-07 -- re-derive, this face is behind the panel it is built on
- `scripts/etf_book_universe_leg_impact.py` rc=3 0.9s chain-named=no -- STALE: panel 2026-11-27 behind daily lane 2026-12-07 -- re-run derive()
- `scripts/etf_class_label_audit.py` rc=3 1.0s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_paper_marks.py` rc=3 0.7s chain-named=no -- STALE ledger bytes moved since this face was written (8f915f7025c4 -> 4fc079d89ffe)
- `scripts/live_picks_tradability_audit.py` rc=3 2.2s chain-named=no -- STALE: cutoff 2026-12-04 -> 2026-12-07

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 2

- `scripts/daily_panel_dedupe_census.py` rc=1 2.6s chain-named=no -- consumers.exposed published=['live/paper.py', 'monitor/build_status.py', 'scripts/build_premium_panel.py', 'scripts/ce_transfer.py', 'scripts/cn_trend_etf_p1.py', 'scripts/combined_exit_screen.py', 's
- `scripts/etf_book_universe_leg_audit.py` rc=3 9.9s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sz159650': '2026-11-25'} -> {'sh512390': '2026-09-04', 'sh530080': '2026-11-

### No answer inside the budget -- 9

- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_floor.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_ladder.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
