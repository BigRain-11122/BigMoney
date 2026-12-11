# Was the live book's first five weeks normal?

generated 2026-12-11T03:59:09+0800 · cutoff 2026-12-10 · ledger results/etf_book_forward/LEDGER.json (sha16 86be69c20fb0a921)

<!-- expectation-rows -->

## The record

| | live | backtest, whole history |
|---|---|---|
| bars | 35 (2026-10-23 to 2026-12-10) | 1682 (2020-01-02 to 2026-12-10) |
| total return | -0.32% | CAGR +9.19% |
| drawdown | -1.90% | worst -12.59% |
| annualised vol | 10.94% | 9.87% |
| cash share | 15.72% | mean 28.84% |

## Which ruler

The ledger books cash carry on 31 of its 35 bars, so the distribution below is the carry-on arm; the same book with cash earning nothing earns +8.60% a year against +9.19%, i.e. the ladder is worth 0.587 pp/yr and is not a rounding error.

Self-contradiction found in the ledger, reported not patched: the ledger's `config.cash` field ('cash leg earns 0 in the ledger (disclosed, not modelled away)') contradicts its own bars: 31 of 35 book a positive carry, and its `engine.cash_leg` says the repo ladder is charged. This face reads the bars, and says so rather than picking the string.

## Where the live window sits

| window | windows | live return | at or below | one in | live drawdown | as deep or deeper | one in |
|---|---|---|---|---|---|---|---|
| 4 weeks | 1662 (80 disjoint) | -0.32% | 33.4% | 3 | -1.90% | 52.0% | 2 |
| 5 weeks (the live window) | 1657 (64 disjoint) | -0.32% | 32.3% | 3 | -1.90% | 61.2% | 2 |
| 8 weeks | 1641 (40 disjoint) | -0.32% | 32.5% | 3 | -1.90% | 82.5% | 1 |
| 3 months | 1620 (26 disjoint) | -0.32% | 28.3% | 4 | -1.90% | 95.7% | 1 |

## Book minus its four-exposure basket

| window | windows | live excess | at or below | verdict |
|---|---|---|---|---|
| 4 weeks | 1662 | +3.05% | 92.4% | INSIDE_THE_USUAL_RANGE |
| 5 weeks (the live window) | 1657 | +3.05% | 89.4% | INSIDE_THE_USUAL_RANGE |
| 8 weeks | 1641 | +3.05% | 83.9% | INSIDE_THE_USUAL_RANGE |
| 3 months | 1620 | +3.05% | 79.4% | INSIDE_THE_USUAL_RANGE |

## How long the book stays under water

| depth reached | episodes | recovered | median bars | p90 bars | share back within 63 bars |
|---|---|---|---|---|---|
| 1.14% deep | 26 | 25 | 14 | 145 | 72.0% |
| 2.70% deep | 15 | 14 | 56 | 198 | 50.0% |

## Verdict

The live book is -0.32% after 35 bars (2026-10-23 to 2026-12-10). In this book's own history, 32.3% of 26-bar windows ended at or below that, i.e. roughly one window in 3; the drawdown of 1.90% was matched or exceeded by 61.2% of windows (one in 2). Against a plain four-ETF basket the same window is +3.05pp, which sits at the 89.4% mark of the book's own excess windows. Reaching this depth has happened 26 times since 2020-01-02; the book came back in a median of 14 bars (72% within a quarter), so the honest expectation is weeks under water, not days.

## What this does not say

- 26 bars is five weeks. The overlapping window count is not a sample size; the disjoint count is, and both are printed.
- The pool is today's listed ETFs, so the equity sleeve still carries survivorship (inherited from the backtest, not introduced here).
- A window inside the historical range is not evidence the book is fine -- it is evidence that nothing in these five weeks separates it from the backtest.
- The live book is running at 10.94% annualised vol against an 8.00% target on a 26-bar estimate: the vol window is the one number this face cannot separate from noise at this length.
- Research output, not an investment recommendation.

<!-- expectation-rows -->
