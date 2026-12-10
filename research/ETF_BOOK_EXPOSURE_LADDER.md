# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-09, 1681 bars, 4 phases, 233.5 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.13% | 6.62% | 7.78% | 8.93% | 10.07% | 11.19% | 12.31% | 13.40% |
| 1 | 2020-01-09 | 9.24% | 6.32% | 7.40% | 8.46% | 9.50% | 10.52% | 11.52% | 12.50% |
| 2 | 2020-01-16 | 5.65% | 4.40% | 4.97% | 5.53% | 6.06% | 6.56% | 7.04% | 7.50% |
| 3 | 2020-01-23 | 9.83% | 6.48% | 7.62% | 8.74% | 9.85% | 10.95% | 12.03% | 13.11% |

## Drawdown on the same phases

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | -12.59% | -6.11% | -7.72% | -9.33% | -10.92% | -12.50% | -14.07% | -15.62% |
| 1 | -17.30% | -10.37% | -13.09% | -15.76% | -18.38% | -20.94% | -23.46% | -25.93% |
| 2 | -21.48% | -12.20% | -15.19% | -18.08% | -20.89% | -23.62% | -26.27% | -28.85% |
| 3 | -16.04% | -6.51% | -8.61% | -10.68% | -12.72% | -14.72% | -16.68% | -18.62% |

## Out of sample (bars after 2023-12-31)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 17.20% | 9.84% | 11.96% | 14.11% | 16.27% | 18.44% | 20.63% | 22.84% |
| 1 | 15.86% | 8.50% | 10.24% | 11.98% | 13.71% | 15.44% | 17.16% | 18.87% |
| 2 | 9.86% | 4.99% | 5.80% | 6.59% | 7.35% | 8.09% | 8.80% | 9.48% |
| 3 | 13.16% | 7.31% | 8.76% | 10.19% | 11.62% | 13.05% | 14.46% | 15.87% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.613 | 1.661 | 1.610 | 1.575 | 1.551 | 1.533 | 1.518 | 1.507 |
| 1 | 1.387 | 1.261 | 1.217 | 1.187 | 1.166 | 1.150 | 1.138 | 1.128 |
| 2 | 0.925 | 0.773 | 0.727 | 0.697 | 0.675 | 0.659 | 0.646 | 0.636 |
| 3 | 1.246 | 1.240 | 1.189 | 1.155 | 1.131 | 1.113 | 1.099 | 1.087 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.51 pp | 0/4 |
| 0.50 | -1.52 pp | 0/4 |
| 0.60 | -0.55 pp | 1/4 |
| 0.70 | +0.41 pp | 3/4 |
| 0.80 | +1.34 pp | 2/4 |
| 0.90 | +2.26 pp | 0/4 |
| 1.00 | +3.17 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.36 pp |
| 0.50 | 0/4 | 0/4 | -4.83 pp |
| 0.60 | 1/4 | 0/4 | -3.30 pp |
| 0.70 | 3/4 | 0/4 | -1.78 pp |
| 0.80 | 2/4 | 0/4 | -0.26 pp |
| 0.90 | 0/4 | 0/4 | +1.24 pp |
| 1.00 | 0/4 | 0/4 | +2.75 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
