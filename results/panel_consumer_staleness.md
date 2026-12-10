<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-10T17:36:00
- evidence_cutoff (daily lane tail): 2026-12-09 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:1**

## Coverage

| consumers that import the panel | 267 |
|---|---|
| ... and expose a `check` | 131 |
| ... answered | 119 |
| ... with no `check` to ask | 136 |
| elapsed | 124.4s |

## Buckets

- **ok**: 111
- **stale**: 7
- **timeout**: 12
- **unlabeled**: 1

### Needs a re-derive (rc3 + STALE/face missing) -- 7

- `scripts/etf_book_curve_publish.py` rc=3 0.1s chain-named=yes -- STALE: published face results/etf_nobond_vt.json moved under this curve
- `scripts/etf_book_free_day_leverage.py` rc=3 1.4s chain-named=yes -- STALE face cutoff 2026-12-08 behind the production card's bar 2026-12-09 -- rerun `run`
- `scripts/etf_book_lag_yearbook.py` rc=3 1.3s chain-named=yes -- STALE face cutoff 2026-12-08 behind the production card's bar 2026-12-09 -- rerun `run`
- `scripts/etf_book_name_leave_one_out.py` rc=0 1.2s chain-named=no -- STALE: face priced on 2026-12-08, panel tail is 2026-12-09 -- run this writer
- `scripts/etf_book_year_gate.py` rc=2 1.4s chain-named=yes -- stale: gate panel is on 2026-12-09 while the official calendar expects 2026-12-10
- `scripts/etf_paper_marks.py` rc=3 1.0s chain-named=no -- STALE ledger bytes moved since this face was written (655c0baed021 -> 32f46146652a)
- `scripts/etf_robust_grid_books.py` rc=0 1.4s chain-named=no -- STALE_PANEL: worst |mine - published| = 0.0620 > 0.002 -- the published grid was built on an earlier panel; this face re-ran on the live one. Cost arithmetic is verified from the drops instead (see a)

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 1

- `scripts/daily_panel_dedupe_census.py` rc=1 2.7s chain-named=no -- consumers.counts published={'MENTIONS_ONLY': 1179, 'SINGLE_FILE': 94, 'GLOB_DEDUPES': 5, 'GLOB_NO_DEDUPE': 44, 'PER_FILE_WRITER': 20} fresh={'MENTIONS_ONLY': 1189, 'SINGLE_FILE': 94, 'GLOB_DEDUPES': 5

### No answer inside the budget -- 12

- `scripts/bench_cash_window_sensitivity.py` rc=None 45.4s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.4s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/defensive_ruler_flip_subperiods.py` rc=None 45.4s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_fill_feasibility.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_floor.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_ladder.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
