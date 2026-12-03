<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-12-02T22:51:06
- evidence_cutoff (daily lane tail): 2026-12-02 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:2**

## Coverage

| consumers that import the panel | 207 |
|---|---|
| ... and expose a `check` | 88 |
| ... answered | 80 |
| ... with no `check` to ask | 119 |
| elapsed | 104.3s |

## Buckets

- **ok**: 68
- **stale**: 10
- **timeout**: 8
- **unlabeled**: 2

### Needs a re-derive (rc3 + STALE/face missing) -- 10

- `scripts/defensive_ruler_flip_subperiods.py` rc=3 3.3s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_admit_cost_ladder.py` rc=3 3.3s chain-named=yes -- [check] PROBLEMS | verdict=PASS_IS_A_COST_ASSUMPTION | n_arms=4 survivors_20bp=[] | problems=["STALE a quoted face moved: stored {'published_arms': '1f068aa559336e5bc8be8400c4e4cf1b97f59a5a6d46a997ff8
- `scripts/etf_book_concentration_levers.py` rc=1 1.6s chain-named=yes -- [check] DRIFT STALE the quoted receipt moved: published 11.45 -> 11.4800
- `scripts/etf_book_entry_window_yield.py` rc=1 2.1s chain-named=no -- - STALE: face cutoff 2026-11-27 != panel last bar 2026-12-02
- `scripts/etf_book_instrument_concentration.py` rc=1 1.9s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (e719648703faf1b0 -> bb4d613de5029748)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.2s chain-named=no -- STALE newest ticket moved: TICKET-2026-11-24.json -> TICKET-2026-12-02.json
- `scripts/etf_book_premium_leak.py` rc=1 0.2s chain-named=yes -- - STALE: snapshot panel is 29 files (sha fa30a0717011e8f6) but this face was written against 'ec1e7a153bd6e568'/28
- `scripts/etf_book_universe_leg_impact.py` rc=3 1.7s chain-named=no -- STALE: panel 2026-11-27 behind daily lane 2026-12-02 -- re-run derive()
- `scripts/etf_class_label_audit.py` rc=3 2.1s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_paper_marks.py` rc=3 1.4s chain-named=no -- STALE ledger bytes moved since this face was written (8f915f7025c4 -> 612b3c010395)

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 2

- `scripts/etf_book_bootstrap_ci.py` rc=3 2.6s chain-named=no -- - maxdd does not match the reference face at the same cutoff
- `scripts/etf_book_universe_leg_audit.py` rc=3 12.5s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sz159650': '2026-11-25'} -> {'sh512390': '2026-09-04', 'sh530080': '2026-11-

### No answer inside the budget -- 8

- `scripts/bench_cash_window_sensitivity.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.3s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.3s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
