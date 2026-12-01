# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-11-30, 1674 bars, 4 phases, 297.3 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.17% | 6.65% | 7.81% | 8.97% | 10.11% | 11.24% | 12.36% | 13.47% |
| 1 | 2020-01-09 | 9.03% | 6.25% | 7.30% | 8.34% | 9.35% | 10.35% | 11.33% | 12.29% |
| 2 | 2020-01-16 | 5.56% | 4.36% | 4.93% | 5.47% | 5.99% | 6.48% | 6.95% | 7.40% |
| 3 | 2020-01-23 | 9.89% | 6.52% | 7.66% | 8.79% | 9.90% | 11.01% | 12.11% | 13.19% |

## Drawdown on the same phases

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | -12.59% | -6.11% | -7.72% | -9.33% | -10.92% | -12.50% | -14.07% | -15.62% |
| 1 | -17.30% | -10.65% | -13.43% | -16.15% | -18.82% | -21.44% | -24.00% | -26.51% |
| 2 | -21.48% | -12.20% | -15.19% | -18.08% | -20.89% | -23.62% | -26.27% | -28.85% |
| 3 | -16.04% | -6.51% | -8.61% | -10.68% | -12.72% | -14.72% | -16.68% | -18.62% |

## Out of sample (bars after 2023-12-31)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 17.39% | 9.93% | 12.08% | 14.25% | 16.43% | 18.63% | 20.85% | 23.08% |
| 1 | 15.39% | 8.33% | 10.03% | 11.72% | 13.40% | 15.08% | 16.75% | 18.40% |
| 2 | 9.69% | 4.91% | 5.70% | 6.46% | 7.20% | 7.91% | 8.60% | 9.26% |
| 3 | 13.34% | 7.40% | 8.86% | 10.32% | 11.77% | 13.22% | 14.66% | 16.09% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.626 | 1.672 | 1.621 | 1.587 | 1.562 | 1.544 | 1.530 | 1.518 |
| 1 | 1.348 | 1.235 | 1.190 | 1.161 | 1.140 | 1.124 | 1.111 | 1.102 |
| 2 | 0.909 | 0.759 | 0.714 | 0.684 | 0.662 | 0.646 | 0.633 | 0.623 |
| 3 | 1.259 | 1.251 | 1.200 | 1.166 | 1.142 | 1.124 | 1.109 | 1.098 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.47 pp | 0/4 |
| 0.50 | -1.49 pp | 0/4 |
| 0.60 | -0.52 pp | 1/4 |
| 0.70 | +0.42 pp | 3/4 |
| 0.80 | +1.36 pp | 2/4 |
| 0.90 | +2.28 pp | 0/4 |
| 1.00 | +3.17 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.31 pp |
| 0.50 | 0/4 | 0/4 | -4.79 pp |
| 0.60 | 1/4 | 0/4 | -3.27 pp |
| 0.70 | 3/4 | 0/4 | -1.75 pp |
| 0.80 | 2/4 | 0/4 | -0.24 pp |
| 0.90 | 0/4 | 0/4 | +1.26 pp |
| 1.00 | 0/4 | 0/4 | +2.75 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
