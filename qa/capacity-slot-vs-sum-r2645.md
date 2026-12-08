# QA — capacity slot-vs-sum (r2645)

Face: `scripts/etf_book_capacity_slot_vs_sum.py`
Result: `results/etf_book_capacity_slot_vs_sum.json`
Research: `research/ETF_BOOK_CAPACITY_SLOT_VS_SUM.md`
Cutoff: 2026-12-08 (both receipts) · machine bm-c

## Gate results

| check | command | result |
|---|---|---|
| selftest | `python scripts/etf_book_capacity_slot_vs_sum.py selftest` | **8/8 PASS** |
| run | `... run` | rc0 · verdict `C1_PASS_IS_A_SUM_ARTIFACT` |
| check | `... check` | rc0 `CHECK OK` (face agrees with its own inputs) |

## What the selftest pins (each is a leg)

1. Equal ADVs → sum/slot ratio exactly 1 (the special case where the sum is right).
2. One small name → the ratio is `Σ/(n·min)`, both readings of the ratio agree, and the artifact
   verdict fires.
3. The three ledger factors close back to the fills capacity (gap ≤ 1 CNY).
4. Neither ruler above the floor → `C1_FAILS_ON_BOTH_RULERS`.
5. A missing receipt is `NO_RECEIPT`, never a zero.
6. Capacity is linear in the participation cap (5% = 5 × 1%).
7. Floor participation is read off the slot ruler, not the sum.
8. A disagreement between the decision block's capital lenses surfaces in `lens_spread`.

## Reproduction of the published numbers

- Published C1 capacity: `32,543,371` read from `results/etf_book_year_gate/YEAR-GATE.json`
  (`books[nobond_vt08*].capacity_cny_1day_5pct`; the face never recomputes it).
- Weakest ADV: `64,977,258` recovered from the gate's decision block
  (`per_name_cny / impact_pct` at the 1M lens); the 10M lens recovers the same value
  (`lens_spread` printed).
- Fills capacity `9,382,584` and mean scale `0.696658` read from the r2644 face; the ledger
  closes to it with gap **0.00**.

## Honest limits

- Receipt-only: a regenerated `YEAR-GATE.json` makes `check` say STALE (rc2), not a silent pass.
- It prices today's live five names at the gate's own capital lens; it does not model the
  rebalance path of the binding name.
- No gate verdict changed here; the equal-weight ruler is offered as a decision, not adopted.
