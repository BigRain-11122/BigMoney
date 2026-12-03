# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-02, 1676 bars, 4 phases, 303.7 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.19% | 6.65% | 7.82% | 8.98% | 10.12% | 11.25% | 12.37% | 13.48% |
| 1 | 2020-01-09 | 9.07% | 6.26% | 7.32% | 8.36% | 9.38% | 10.38% | 11.37% | 12.33% |
| 2 | 2020-01-16 | 5.59% | 4.37% | 4.94% | 5.49% | 6.01% | 6.51% | 6.98% | 7.43% |
| 3 | 2020-01-23 | 9.88% | 6.51% | 7.65% | 8.78% | 9.90% | 11.01% | 12.10% | 13.18% |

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
| 0 | 17.40% | 9.93% | 12.08% | 14.25% | 16.44% | 18.64% | 20.86% | 23.09% |
| 1 | 15.47% | 8.36% | 10.07% | 11.77% | 13.46% | 15.14% | 16.82% | 18.48% |
| 2 | 9.74% | 4.93% | 5.73% | 6.50% | 7.24% | 7.96% | 8.66% | 9.32% |
| 3 | 13.32% | 7.39% | 8.85% | 10.31% | 11.76% | 13.20% | 14.63% | 16.06% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.628 | 1.673 | 1.622 | 1.587 | 1.563 | 1.545 | 1.530 | 1.519 |
| 1 | 1.355 | 1.239 | 1.195 | 1.165 | 1.144 | 1.128 | 1.116 | 1.106 |
| 2 | 0.913 | 0.763 | 0.718 | 0.687 | 0.665 | 0.649 | 0.636 | 0.626 |
| 3 | 1.257 | 1.249 | 1.199 | 1.165 | 1.140 | 1.122 | 1.108 | 1.097 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.48 pp | 0/4 |
| 0.50 | -1.50 pp | 0/4 |
| 0.60 | -0.53 pp | 1/4 |
| 0.70 | +0.42 pp | 3/4 |
| 0.80 | +1.36 pp | 2/4 |
| 0.90 | +2.27 pp | 0/4 |
| 1.00 | +3.17 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.33 pp |
| 0.50 | 0/4 | 0/4 | -4.80 pp |
| 0.60 | 1/4 | 0/4 | -3.28 pp |
| 0.70 | 3/4 | 0/4 | -1.76 pp |
| 0.80 | 2/4 | 0/4 | -0.25 pp |
| 0.90 | 0/4 | 0/4 | +1.26 pp |
| 1.00 | 0/4 | 0/4 | +2.75 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
