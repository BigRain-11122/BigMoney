<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-11T08:19:44
- evidence_cutoff (daily lane tail): 2026-12-10 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:3**

## Coverage

| consumers that import the panel | 278 |
|---|---|
| ... and expose a `check` | 141 |
| ... answered | 129 |
| ... with no `check` to ask | 137 |
| elapsed | 143.3s |

## Buckets

- **ok**: 112
- **stale**: 14
- **timeout**: 12
- **unlabeled**: 3

### Needs a re-derive (rc3 + STALE/face missing) -- 14

- `scripts/bench_cash_window_sensitivity.py` rc=1 38.2s chain-named=no -- - STALE: face is priced on 2026-12-09, panel now ends 2026-12-10
- `scripts/daily_twin_agreement_census.py` rc=3 0.8s chain-named=no -- STALE 159901 AGREE_OVERLAP/1680 bars -> AGREE_OVERLAP/1681 bars ; 159915 AGREE_OVERLAP/1680 bars -> AGREE_OVERLAP/1681 bars ; 159919 AGREE_OVERLAP/1681 bars -> AGREE_OVERLAP/1682 bars ; 159920 AGREE_O
- `scripts/defensive_ruler_flip_subperiods.py` rc=3 0.9s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_entry_window_yield.py` rc=1 0.9s chain-named=no -- - STALE: face cutoff 2026-12-09 != panel last bar 2026-12-10
- `scripts/etf_book_instrument_concentration.py` rc=1 0.9s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (a081cce6e93be8e5 -> 99da25a49fe76acd)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.1s chain-named=no -- STALE newest ticket moved: TICKET-2026-12-09.json -> TICKET-2026-12-10.json
- `scripts/etf_book_losing_odds.py` rc=3 0.9s chain-named=no -- STALE face priced bar 2026-12-09, results/etf_nobond_vt.json carries 2026-12-10 -- re-derive, this face is behind the panel it is built on
- `scripts/etf_book_name_leave_one_out.py` rc=0 0.9s chain-named=no -- STALE: face priced on 2026-12-08, panel tail is 2026-12-10 -- run this writer
- `scripts/etf_book_universe_leg_impact.py` rc=3 1.1s chain-named=no -- STALE: panel 2026-12-09 behind daily lane 2026-12-10 -- re-run derive()
- `scripts/etf_book_width_impact_toll.py` rc=1 1.0s chain-named=no -- CHECK FAILED: ladder toll moved (STALE); rung-3 ticket moved (STALE); cutoff vs ladder face
- `scripts/etf_class_label_audit.py` rc=3 1.0s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_paper_marks.py` rc=3 0.7s chain-named=no -- STALE ledger bytes moved since this face was written (655c0baed021 -> 3738d0455b4b)
- `scripts/etf_robust_grid_books.py` rc=0 1.0s chain-named=no -- STALE_PANEL: worst |mine - published| = 0.0620 > 0.002 -- the published grid was built on an earlier panel; this face re-ran on the live one. Cost arithmetic is verified from the drops instead (see a)
- `scripts/live_picks_tradability_audit.py` rc=3 2.1s chain-named=no -- STALE: cutoff 2026-12-09 -> 2026-12-10

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 3

- `scripts/daily_panel_dedupe_census.py` rc=1 2.6s chain-named=no -- consumers.counts published={'MENTIONS_ONLY': 1179, 'SINGLE_FILE': 94, 'GLOB_DEDUPES': 5, 'GLOB_NO_DEDUPE': 44, 'PER_FILE_WRITER': 20} fresh={'MENTIONS_ONLY': 1198, 'SINGLE_FILE': 94, 'GLOB_DEDUPES': 5
- `scripts/etf_book_bootstrap_ci.py` rc=3 0.9s chain-named=no -- - sharpe does not match the reference face at the same cutoff
- `scripts/etf_book_universe_leg_audit.py` rc=3 11.4s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sh512970': '2026-12-02', 'sz159336': '2026-12-07'} -> {'sh512390': '2026-09-

### No answer inside the budget -- 12

- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cap_weight_path.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_fill_feasibility.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_floor.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_ladder.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_rebal_capacity.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
