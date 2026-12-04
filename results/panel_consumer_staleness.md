<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-04T15:42:18
- evidence_cutoff (daily lane tail): 2026-12-04 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:1**

## Coverage

| consumers that import the panel | 216 |
|---|---|
| ... and expose a `check` | 94 |
| ... answered | 84 |
| ... with no `check` to ask | 122 |
| elapsed | 103.1s |

## Buckets

- **ok**: 68
- **stale**: 15
- **timeout**: 10
- **unlabeled**: 1

### Needs a re-derive (rc3 + STALE/face missing) -- 15

- `scripts/book_pair_blend.py` rc=3 0.2s chain-named=yes -- STALE: etf panel bytes moved since this face was written (102742B@2026-12-03T16:07:34 -> 102804B@2026-12-04T15:32:22)
- `scripts/defensive_ruler_flip_subperiods.py` rc=3 1.9s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_cohort_age.py` rc=3 1.1s chain-named=yes -- STALE: the face was priced on 2026-12-03, the panel now prices 2026-12-04
- `scripts/etf_book_derisk_rule.py` rc=2 2.5s chain-named=yes -- derisk rule: CHECK FAIL: the panel moved under this face -- stale: it priced 2026-12-03, the live panel is 2026-12-04 (rebuild it)
- `scripts/etf_book_dividend_credit.py` rc=3 2.3s chain-named=yes -- check STALE: this face priced a book the panel has since left behind
- `scripts/etf_book_entry_window_yield.py` rc=1 1.2s chain-named=no -- - STALE: face cutoff 2026-11-27 != panel last bar 2026-12-03
- `scripts/etf_book_holder_patience_pre2020.py` rc=3 1.2s chain-named=yes -- STALE: the panel moved under this face -- it priced 2026-12-03, the disk tail is 2026-12-04
- `scripts/etf_book_instrument_concentration.py` rc=1 1.2s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (e719648703faf1b0 -> bb4d613de5029748)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.2s chain-named=no -- STALE newest ticket moved: TICKET-2026-11-24.json -> TICKET-2026-12-03.json
- `scripts/etf_book_universe_birth.py` rc=3 1.2s chain-named=yes -- STALE: the face was priced on 2026-12-03, the panel now prices 2026-12-04
- `scripts/etf_book_universe_leg_impact.py` rc=3 1.0s chain-named=no -- STALE: panel 2026-11-27 behind daily lane 2026-12-04 -- re-run derive()
- `scripts/etf_book_width_return.py` rc=1 0.1s chain-named=yes -- - STALE FACE_BEHIND_ANCHOR: this face prices 2026-12-02 but its input data/daily/sh510300.csv + data/daily/sh510500.csv + data/daily/sh512100.csv already reads 2026-12-03 -- nobody re-ran this writer
- `scripts/etf_book_year_gate.py` rc=2 1.1s chain-named=yes -- stale: gate panel is on 2026-12-03 while the official calendar expects 2026-12-04
- `scripts/etf_class_label_audit.py` rc=3 1.1s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_paper_marks.py` rc=3 0.7s chain-named=no -- STALE ledger bytes moved since this face was written (8f915f7025c4 -> f02aa73c02b7)

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 1

- `scripts/etf_book_universe_leg_audit.py` rc=3 10.5s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sz159650': '2026-11-25'} -> {'sh512390': '2026-09-04', 'sh530080': '2026-11-

### No answer inside the budget -- 10

- `scripts/bench_cash_window_sensitivity.py` rc=None 45.4s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.3s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.4s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.3s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_floor.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_grid_ladder.py` rc=None 45.1s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
