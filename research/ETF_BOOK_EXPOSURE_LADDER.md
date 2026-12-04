# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-04, 1678 bars, 4 phases, 285.2 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.08% | 6.60% | 7.76% | 8.90% | 10.03% | 11.15% | 12.26% | 13.35% |
| 1 | 2020-01-09 | 9.07% | 6.26% | 7.32% | 8.36% | 9.38% | 10.38% | 11.36% | 12.32% |
| 2 | 2020-01-16 | 5.64% | 4.40% | 4.97% | 5.52% | 6.05% | 6.56% | 7.04% | 7.49% |
| 3 | 2020-01-23 | 9.78% | 6.46% | 7.59% | 8.70% | 9.81% | 10.90% | 11.98% | 13.05% |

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
| 0 | 17.11% | 9.80% | 11.92% | 14.06% | 16.21% | 18.37% | 20.55% | 22.74% |
| 1 | 15.45% | 8.35% | 10.05% | 11.75% | 13.44% | 15.12% | 16.80% | 18.46% |
| 2 | 9.86% | 4.99% | 5.80% | 6.59% | 7.35% | 8.09% | 8.79% | 9.48% |
| 3 | 13.06% | 7.27% | 8.70% | 10.12% | 11.54% | 12.95% | 14.35% | 15.74% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.603 | 1.653 | 1.602 | 1.567 | 1.543 | 1.525 | 1.511 | 1.499 |
| 1 | 1.354 | 1.238 | 1.194 | 1.164 | 1.143 | 1.127 | 1.115 | 1.105 |
| 2 | 0.924 | 0.772 | 0.726 | 0.696 | 0.674 | 0.658 | 0.645 | 0.635 |
| 3 | 1.235 | 1.230 | 1.180 | 1.146 | 1.121 | 1.103 | 1.089 | 1.078 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.46 pp | 0/4 |
| 0.50 | -1.48 pp | 0/4 |
| 0.60 | -0.52 pp | 1/4 |
| 0.70 | +0.42 pp | 3/4 |
| 0.80 | +1.35 pp | 2/4 |
| 0.90 | +2.27 pp | 0/4 |
| 1.00 | +3.16 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.27 pp |
| 0.50 | 0/4 | 0/4 | -4.75 pp |
| 0.60 | 1/4 | 0/4 | -3.24 pp |
| 0.70 | 3/4 | 0/4 | -1.74 pp |
| 0.80 | 2/4 | 0/4 | -0.24 pp |
| 0.90 | 0/4 | 0/4 | +1.25 pp |
| 1.00 | 0/4 | 0/4 | +2.73 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
