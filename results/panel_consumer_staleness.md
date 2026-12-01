<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-01T16:14:41
- evidence_cutoff (daily lane tail): 2026-11-30 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:2**

## Coverage

| consumers that import the panel | 202 |
|---|---|
| ... and expose a `check` | 83 |
| ... answered | 75 |
| ... with no `check` to ask | 119 |
| elapsed | 98.6s |

## Buckets

- **ok**: 64
- **stale**: 9
- **timeout**: 8
- **unlabeled**: 2

### Needs a re-derive (rc3 + STALE/face missing) -- 9

- `scripts/defensive_ruler_flip_subperiods.py` rc=3 1.2s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_entry_window_yield.py` rc=1 1.2s chain-named=no -- - STALE: face cutoff 2026-11-27 != panel last bar 2026-11-30
- `scripts/etf_book_instrument_concentration.py` rc=1 1.3s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (e719648703faf1b0 -> d0e06881bd461061)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.2s chain-named=no -- STALE newest ticket moved: TICKET-2026-11-24.json -> TICKET-2026-11-30.json
- `scripts/etf_book_premium_leak.py` rc=1 0.2s chain-named=yes -- - STALE: snapshot panel is 28 files (sha ec1e7a153bd6e568) but this face was written against '8805b74e7aa32eaf'/27
- `scripts/etf_book_universe_leg_impact.py` rc=3 1.1s chain-named=no -- STALE: panel 2026-11-27 behind daily lane 2026-11-30 -- re-run derive()
- `scripts/etf_book_year_gate.py` rc=2 1.1s chain-named=yes -- stale: gate panel is on 2026-11-30 while the official calendar expects 2026-12-01
- `scripts/etf_class_label_audit.py` rc=3 1.1s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_paper_marks.py` rc=3 0.8s chain-named=no -- STALE ledger bytes moved since this face was written (8f915f7025c4 -> 354c66b30ee4)

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 2

- `scripts/etf_book_bootstrap_ci.py` rc=3 1.1s chain-named=no -- - maxdd does not match the reference face at the same cutoff
- `scripts/etf_book_universe_leg_audit.py` rc=3 10.4s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sz159650': '2026-11-25'} -> {'sh512390': '2026-09-04', 'sh530080': '2026-11-

### No answer inside the budget -- 8

- `scripts/bench_cash_window_sensitivity.py` rc=None 45.3s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.3s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.3s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.1s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
