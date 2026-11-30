<!-- marker:panel_consumer_staleness -->

# Panel consumers, asked whether they still agree with the tree

- generated: 2026-11-30T19:29:30
- evidence_cutoff (daily lane tail): 2026-11-30 across 1724 files
- panel module sha256: `ab0f8cae36075899`
- verdict: **UNLABELED_DRIFT_OR_DEFECT:3**

## Coverage

| consumers that import the panel | 199 |
|---|---|
| ... and expose a `check` | 81 |
| ... answered | 73 |
| ... with no `check` to ask | 118 |
| elapsed | 101.4s |

## Buckets

- **ok**: 50
- **stale**: 20
- **timeout**: 8
- **unlabeled**: 3

### Needs a re-derive (rc3 + STALE/face missing) -- 20

- `scripts/book_pair_blend.py` rc=3 0.2s chain-named=yes -- STALE: etf panel bytes moved since this face was written (102490B@2026-11-27T15:33:57 -> 100885B@2026-11-30T18:45:16)
- `scripts/defensive_ruler_flip_subperiods.py` rc=3 1.8s chain-named=no -- STALE: source bytes moved: results/etf_nobond_vt.json
- `scripts/etf_book_admit_cost_ladder.py` rc=3 1.8s chain-named=yes -- [check] PROBLEMS | verdict=PASS_IS_A_COST_ASSUMPTION | n_arms=2 survivors_20bp=[] | problems=["STALE a quoted face moved: stored {'published_arms': 'f93dbd23e733ae2fcc87fedc28c456ce03735cfff1ba3699621
- `scripts/etf_book_concentration_levers.py` rc=1 1.7s chain-named=yes -- [check] DRIFT STALE the quoted receipt moved: published 10.94 -> 11.3700
- `scripts/etf_book_derisk_rule.py` rc=2 2.3s chain-named=yes -- derisk rule: CHECK FAIL: the panel moved under this face -- stale: it priced 2026-11-27, the live panel is 2026-11-30 (rebuild it)
- `scripts/etf_book_dividend_credit.py` rc=3 2.2s chain-named=yes -- check STALE: this face priced a book the panel has since left behind
- `scripts/etf_book_entry_window_yield.py` rc=1 1.8s chain-named=no -- - STALE: face cutoff 2026-11-27 != panel last bar 2026-11-30
- `scripts/etf_book_hysteresis.py` rc=2 1.8s chain-named=yes -- [FAIL] face is stale: priced on 2026-11-27 while the production card is on 2026-11-30
- `scripts/etf_book_instrument_concentration.py` rc=1 1.8s chain-named=no -- - STALE upstream etf_nobond_vt.json bytes moved (e719648703faf1b0 -> d0e06881bd461061)
- `scripts/etf_book_k_identity_bar.py` rc=3 0.1s chain-named=no -- STALE newest ticket moved: TICKET-2026-11-24.json -> TICKET-2026-11-30.json
- `scripts/etf_book_leverage_budget.py` rc=2 1.2s chain-named=yes -- check STALE: results/etf_nobond_vt.json moved (2026-11-30T17:03:56+08:00 -> 2026-11-30T19:03:57+08:00) -- re-run to rebuild
- `scripts/etf_book_premium_leak.py` rc=1 0.2s chain-named=yes -- - STALE: snapshot panel is 27 files (sha 8805b74e7aa32eaf) but this face was written against 'a1b67d57a985d2cb'/26
- `scripts/etf_book_rebal_adoption.py` rc=3 1.8s chain-named=yes -- [check] STALE results/etf_nobond_vt.json is now priced on 2026-11-30 but this receipt compared against 2026-11-27 -- repricing this file on the book's bar is the fix (r2160)
- `scripts/etf_book_return_regime.py` rc=3 1.9s chain-named=yes -- STALE: the ticket pointer moved from results\etf_book_order\TICKET-2026-11-27.json to results\etf_book_order\TICKET-2026-11-30.json
- `scripts/etf_book_size_rulers_decision.py` rc=1 0.2s chain-named=yes -- MISMATCH receipt priced 'TICKET-2026-11-27.json', newest ticket is 'TICKET-2026-11-30.json' (a stale receipt)
- `scripts/etf_book_universe_leg_impact.py` rc=3 1.7s chain-named=no -- STALE: panel 2026-11-27 behind daily lane 2026-11-30 -- re-run derive()
- `scripts/etf_book_width_return.py` rc=1 0.1s chain-named=yes -- - STALE FACE_BEHIND_ANCHOR: this face prices 2026-11-27 but its input data/daily/sh510300.csv + data/daily/sh510500.csv + data/daily/sh512100.csv already reads 2026-11-30 -- nobody re-ran this writer
- `scripts/etf_book_year_gate.py` rc=2 1.6s chain-named=yes -- stale: gate panel is on 2026-11-27 while the official calendar expects 2026-11-30
- `scripts/etf_class_label_audit.py` rc=3 1.6s chain-named=no -- STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved since this face was written
- `scripts/etf_paper_marks.py` rc=3 1.1s chain-named=no -- STALE ledger bytes moved since this face was written (316f8246f2cf -> c7bd0faa6270)

### Failed without saying why (rc3, no contract word) -- the chain will never heal these -- 3

- `scripts/etf_book_bootstrap_ci.py` rc=3 1.7s chain-named=no -- - maxdd does not match the reference face at the same cutoff
- `scripts/etf_book_capacity_at_size.py` rc=1 0.2s chain-named=yes -- {"ok": false, "problems": ["面回答的是 2026-11-27 的票面，盘上最新是 2026-11-30（陈旧面：先跑 run）"], "verdict": "ADMIT_AT_THIS_SIZE", "reading_pct": 0.3448}
- `scripts/etf_book_universe_leg_audit.py` rc=3 11.3s chain-named=no -- - laggards moved: {'sh512390': '2026-09-04', 'sh530080': '2026-11-12', 'sz159528': '2026-11-18', 'sh563280': '2026-11-23', 'sz159650': '2026-11-25'} -> {'sh512390': '2026-09-04', 'sh530080': '2026-11-

### No answer inside the budget -- 8

- `scripts/bench_cash_window_sensitivity.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/bench_defensive_sleeve_vehicle.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_band_ruler.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cadence_start_dates.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_calendar_book.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_cost_tape.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_permission_persistence.py` rc=None 45.2s chain-named=yes -- no answer in 45s (a check that costs a run)
- `scripts/etf_book_skip_the_exit.py` rc=None 45.2s chain-named=no -- no answer in 45s (a check that costs a run)

## What this face does not prove

- a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)
- check proves a face agrees with its inputs as that script understands them; it does not prove the science
- only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict
- named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question
- budget-capped entries are printed as timeout/not_covered rather than dropped silently
