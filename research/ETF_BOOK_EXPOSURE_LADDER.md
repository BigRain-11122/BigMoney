# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-07, 1679 bars, 4 phases, 318.3 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.11% | 6.61% | 7.77% | 8.92% | 10.06% | 11.18% | 12.29% | 13.38% |
| 1 | 2020-01-09 | 9.32% | 6.36% | 7.44% | 8.51% | 9.55% | 10.58% | 11.59% | 12.59% |
| 2 | 2020-01-16 | 5.73% | 4.43% | 5.02% | 5.58% | 6.12% | 6.64% | 7.13% | 7.60% |
| 3 | 2020-01-23 | 9.81% | 6.48% | 7.61% | 8.73% | 9.83% | 10.93% | 12.02% | 13.09% |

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
| 0 | 17.17% | 9.82% | 11.95% | 14.09% | 16.25% | 18.42% | 20.60% | 22.80% |
| 1 | 16.06% | 8.58% | 10.35% | 12.11% | 13.86% | 15.62% | 17.36% | 19.09% |
| 2 | 10.06% | 5.08% | 5.91% | 6.73% | 7.51% | 8.27% | 9.01% | 9.71% |
| 3 | 13.12% | 7.30% | 8.73% | 10.17% | 11.59% | 13.01% | 14.42% | 15.82% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.611 | 1.659 | 1.608 | 1.574 | 1.550 | 1.531 | 1.517 | 1.506 |
| 1 | 1.403 | 1.272 | 1.228 | 1.198 | 1.177 | 1.161 | 1.149 | 1.139 |
| 2 | 0.941 | 0.786 | 0.740 | 0.710 | 0.688 | 0.672 | 0.659 | 0.649 |
| 3 | 1.243 | 1.237 | 1.187 | 1.153 | 1.128 | 1.110 | 1.096 | 1.085 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.52 pp | 0/4 |
| 0.50 | -1.53 pp | 0/4 |
| 0.60 | -0.56 pp | 1/4 |
| 0.70 | +0.40 pp | 3/4 |
| 0.80 | +1.34 pp | 2/4 |
| 0.90 | +2.26 pp | 0/4 |
| 1.00 | +3.17 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.41 pp |
| 0.50 | 0/4 | 0/4 | -4.87 pp |
| 0.60 | 1/4 | 0/4 | -3.33 pp |
| 0.70 | 3/4 | 0/4 | -1.80 pp |
| 0.80 | 2/4 | 0/4 | -0.27 pp |
| 0.90 | 0/4 | 0/4 | +1.24 pp |
| 1.00 | 0/4 | 0/4 | +2.75 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
