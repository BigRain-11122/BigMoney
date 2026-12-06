# r2521 QA evidence — freshness arms on three published faces + five new S6 legs

Date: 2026-12-06T14:4x+08:00 · machine=bm-c

## 1. selftest (offline legs, incl. the new freshness legs L-F1..L-F3)

- `etf_book_lag_yearbook` : selftest 10/10 PASS
- `etf_book_benchmark_caliber` : selftest 12/12 PASS
- `etf_book_free_day_leverage` : selftest 15/15 PASS

New legs, identical text in all three faces:

- PASS L-F1 a face priced on an older bar than the card calls itself stale
- PASS L-F2 a face priced on the card's own bar does not
- PASS L-F3 a missing reference is unmeasurable, not stale and not fresh

## 2. the arm fires end to end

Face copied to a temp path, only `evidence_cutoff` rewritten to 2026-11-01, module `OUT`
pointed at the copy, the real `check()` called:

```
etf_book_lag_yearbook rc=3 STALE=True  real_cutoff=2026-12-04  PASS
   said: STALE face cutoff 2026-11-01 behind the production card's bar 2026-12-04 -- rerun `run`
etf_book_benchmark_caliber rc=3 STALE=True  real_cutoff=2026-12-04  PASS
   said: STALE face cutoff 2026-11-01 behind the production card's bar 2026-12-04 -- rerun `run`
etf_book_free_day_leverage rc=3 STALE=True  real_cutoff=2026-12-04  PASS
   said: STALE face cutoff 2026-11-01 behind the production card's bar 2026-12-04 -- rerun `run`
evidence 3/3
```

## 3. the five new chain legs (check+writer pairs), run through the real runner

```
  0 etf_book_lag_yearbook           1.1s CHECK_OK verdict=PENALTY_NOT_UNIFORM spread=-1.03pp range=-3.10..+1.99pp
  0 etf_book_benchmark_caliber      1.1s CHECK_OK verdict=EXCESS_SURVIVES_ONE_RULER max_shrink=+1.03pp comparisons_moved=4
  0 etf_book_free_day_leverage      1.1s CHECK_OK verdict=FREE_DAY_SCALES_WITH_LEVERAGE ratio=2.8346 selection=+0.76pp leverage=+0.25pp shares=0.74/0.24
  0 astock_resid_veto_size_split    0.3s CHECK_OK verdict=VETO_LIVES_IN_SMALL_CAP periods=73 edge=0.2664pp
  0 astock_resid_veto_size_dense    0.2s CHECK_OK verdict=PHASE_LUCK base_t=2.20 dense_naive_t=4.09 dense_nw_t=2.55 dense_phase_min_t=1.50
```

Total 3.9s for all five — the price of the reference face is one JSON read, not the
1,719-file panel rebuild (56s measured this round).

## 4. chain runner selftest + structure

- `python Tools\s6_chain_bmc.py --selftest` → **20/20 PASS**
- legs 476 → **481**, duplicate leg names **0**, the five new legs sit at the tail (after
  `etf_book_production`, the face they read).

## What was wrong before this round

| face | docstring promised | check actually did |
|---|---|---|
| `etf_book_lag_yearbook` | "printing STALE ... when the only mover is the served panel's cutoff" | only printed STALE when the face file was **missing** |
| `etf_book_benchmark_caliber` | (same contract implied) | same — missing-file arm only |
| `etf_book_free_day_leverage` | (same) | same |

So on a new bar all three would sit at 2026-12-04 and print CHECK_OK forever (r1850: only
a face that names STALE is paid a re-derive; r2475: a red that never says STALE is never
healed). That is the defect this round closes.
