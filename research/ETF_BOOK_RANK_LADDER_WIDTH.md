# The width drawdown lives in the tail of the ranking — and it is a different event than the narrow book's

`scripts/etf_book_rank_ladder_width.py` · `results/etf_book_rank_ladder_width.json`
· evidence cutoff **2026-12-04** · exploratory, no preregistration, no admission claim.

r2560 closed the mix channel (a per-decision commodity NAME quota buys back 0.31pp of a
10.22pp width spread → a 3.0% share) and left one sentence unanswered: *"after removing the
mix, the remaining ~9.9pp candidate is the tail of the ranking — N35 ranks 6-35 vs N5 ranks
2-5"*. That sentence is now a measurement, and it is not a second backtest: the engine is
equal weight, so the wide book's gross return on **any** bar is exactly

```
book35 = (5/35) · head(ranks 1-5) + (30/35) · tail(ranks 6-35)
```

where `head`/`tail` are the same names renormalised to a 100% allocation. The narrow book is
100% head. So "the width spread is the tail" is arithmetic — a constant blend — and the only
open question is how deep each sleeve actually fell.

## Verdict

**`TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE`**

| sleeve (100% allocation) | window dd 2021-09-14→2022-11-01 |
|---|---|
| head, ranks 1-5 (14.29% of the wide book) | **-9.89%** |
| tail, ranks 6-35 (85.71% of the wide book) | **-28.52%** |
| wide book N35 (net of cost) | -25.93% |
| narrow book N5 (net of cost), same calendar | -10.15% |

- gap between the sleeves **-18.62pp**; the tail sits **2.59pp** from the book itself
  (reproduction band 3.0pp) → the wide book's drawdown *is* its tail.
- the head sleeve of the wide book reproduces the narrow book **bar for bar** (1,677 bars,
  max abs diff **6.7e-15**) — the two sleeves are the same selections, only the blend differs.

## The reading that changes how the published spread should be read

The 10.22pp "width spread" everyone has been quoting is a **full-sample maxdd difference**:
each book measured against *its own* worst 14 months. Those worst 14 months are not the same
14 months.

| book | own peak → trough | own maxdd |
|---|---|---|
| wide N35 | 2021-09-14 → 2022-11-01 | -25.93% |
| tail sleeve (ranks 6-35) | **2021-09-14 → 2022-11-01** | -28.52% |
| narrow N5 | **2024-07-11 → 2024-09-12** | -15.71% |
| head sleeve (ranks 1-5) | **2024-07-11 → 2024-09-12** | -15.50% |

Put on one calendar (the wide book's window), the same two books differ by **15.78pp**, not
10.22pp — because the narrow book barely participated in the 2021-2022 decline at all. The
narrow book's own worst stretch is a **2024 summer** drawdown that the wide book dilutes.

So "widening costs 10.22pp of drawdown" is not one penalty paid in one place. It is two books
that hurt in different regimes, and the wide one is hurt by a tail that − in this sample −
falls 28.5% on its own.

## Depth ladder (each band a 100% sleeve; a band of k names is scaled by 35/k)

| band | names | window dd | cagr | sharpe | full-sample maxdd |
|---|---|---|---|---|---|
| rank 1 | 1 | -19.61% | 21.36% | 1.079 | -21.88% |
| ranks 2-5 | 4 | **-9.26%** | 16.87% | 1.063 | -14.78% |
| ranks 6-10 | 5 | -17.87% | 15.42% | 0.969 | -19.79% |
| ranks 11-20 | 10 | **-30.97%** | 11.32% | 0.769 | -30.98% |
| ranks 21-35 | 15 | -30.31% | 13.80% | 0.859 | -30.32% |

Two things to read here and one thing not to:

1. The damage is **not monotone** in rank depth: ranks 2-5 fell 9.26% while ranks 6-10 fell
   17.87%. Depth alone does not order the damage — the ordering is approximately
   *"top 5 vs everything else"*.
2. The whole degradation happens **below rank 5**: every band from 6 down is worse than
   ranks 2-5 by 8-22pp in the window. That is the same cut the blend identity uses.
3. **Do not read `rank 1` as a sleeve.** One ETF is one bet: its -19.61% is a single-name
   number with a single-name standard error, and its 21.36% CAGR is the same coin. It is
   printed because the ladder must be complete, not because it ranks the bands.

## Controls (all four held)

| control | what it proves | result |
|---|---|---|
| engine identity N35 / N5 | the rank ledger changed nothing | 1,677 bars, max abs diff **0.0** (both) |
| head sleeve vs narrow book (gross) | the head sleeve *is* the narrow selection | 1,677 bars, max abs diff **6.7e-15** |
| per-bar blend identity | head + tail add up to the book | 1,677 bars, max abs diff **2.1e-17** |
| window reproduction | the window is derived, not entered | 2021-09-14 → 2022-11-01 = r2557's, **true** |

## What this face does not say

- One book, one engine, one cutoff (2026-12-04), N35/N5 at R20 / 8bp. No parameter sweep.
- The 3.0pp reproduction band is r2557's random-book band, not a statistical test. The tail
  misses the book by 2.59pp; a band of 2.0pp would flip the verdict to `MIXED_BAND` and the
  card would say so. **The word is worth exactly the band.**
- The tail sleeve's -28.52% is measured over the wide book's window by construction; it is a
  decomposition of an existing event, not a prediction that the tail will fall again.
- Survivorship in the ETF pool is the same bias every face in this family carries.
- Nothing here is a lever. r2557 priced the beta cap (1.58pp of drawdown per 1pp of CAGR),
  r2558 priced name-level repair (0.63pp), r2560 priced the commodity pin (2.06pp of 10.2).
  This face only says **where** the damage sits: below rank 5. Whether a book *should* then
  buy only ranks 1-5 is a different question with its own price — and it is priced.

## Two implementation defects caught by the face's own controls (kept, not tidied away)

1. **`pct_change().fillna(0)` dropped bar 1.** The first run rebuilt the head curve through
   `pct_change()` to "normalise" it; the first element is `NaN`, `fillna(0)` turned it into a
   zero return, and the whole level shifted by 0.039 for the rest of the sample → the
   head-sleeve identity failed and the face refused to publish (`HEAD_SCALE_DRIFT`). The fix
   is to use the curve as built; selftest **L9** now pins the bug.
2. **A "leak" test that could not fail.** The first blend-identity leg added an extra rank to
   the ledger and expected a mismatch — but head+tail already partition ranks 1-35, so
   nothing can leak. The leg now feeds a partition **with a gap** (tail stops at rank 34) and
   asserts the identity breaks.

Regenerate: `python scripts/etf_book_rank_ladder_width.py run` → `run --check` (rc0) →
`--selftest` (23/23). Chain leg `etf_book_rank_ladder_width` added (504 → 505 legs).
