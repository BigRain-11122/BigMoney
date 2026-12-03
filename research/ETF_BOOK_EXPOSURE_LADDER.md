# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-03, 1677 bars, 4 phases, 305.2 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.20% | 6.65% | 7.82% | 8.98% | 10.13% | 11.26% | 12.38% | 13.49% |
| 1 | 2020-01-09 | 9.08% | 6.26% | 7.32% | 8.36% | 9.39% | 10.39% | 11.37% | 12.34% |
| 2 | 2020-01-16 | 5.60% | 4.38% | 4.95% | 5.49% | 6.02% | 6.52% | 6.99% | 7.44% |
| 3 | 2020-01-23 | 9.86% | 6.50% | 7.64% | 8.76% | 9.88% | 10.98% | 12.07% | 13.15% |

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
| 0 | 17.42% | 9.94% | 12.09% | 14.26% | 16.45% | 18.65% | 20.88% | 23.11% |
| 1 | 15.49% | 8.37% | 10.07% | 11.77% | 13.47% | 15.15% | 16.83% | 18.50% |
| 2 | 9.77% | 4.94% | 5.74% | 6.52% | 7.27% | 7.99% | 8.69% | 9.36% |
| 3 | 13.25% | 7.36% | 8.81% | 10.26% | 11.70% | 13.13% | 14.56% | 15.98% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.630 | 1.675 | 1.623 | 1.589 | 1.565 | 1.546 | 1.532 | 1.521 |
| 1 | 1.356 | 1.240 | 1.196 | 1.166 | 1.145 | 1.129 | 1.117 | 1.107 |
| 2 | 0.915 | 0.765 | 0.720 | 0.689 | 0.668 | 0.651 | 0.638 | 0.628 |
| 3 | 1.251 | 1.245 | 1.194 | 1.160 | 1.136 | 1.117 | 1.103 | 1.092 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.49 pp | 0/4 |
| 0.50 | -1.50 pp | 0/4 |
| 0.60 | -0.54 pp | 1/4 |
| 0.70 | +0.42 pp | 3/4 |
| 0.80 | +1.35 pp | 2/4 |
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
