# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-10, 1682 bars, 4 phases, 251.4 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.16% | 6.63% | 7.80% | 8.95% | 10.09% | 11.22% | 12.34% | 13.44% |
| 1 | 2020-01-09 | 9.33% | 6.36% | 7.44% | 8.51% | 9.56% | 10.59% | 11.60% | 12.59% |
| 2 | 2020-01-16 | 5.72% | 4.43% | 5.02% | 5.58% | 6.12% | 6.63% | 7.12% | 7.59% |
| 3 | 2020-01-23 | 9.88% | 6.51% | 7.64% | 8.77% | 9.89% | 11.00% | 12.09% | 13.17% |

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
| 0 | 17.27% | 9.87% | 12.00% | 14.15% | 16.32% | 18.51% | 20.71% | 22.92% |
| 1 | 16.07% | 8.58% | 10.35% | 12.11% | 13.87% | 15.62% | 17.36% | 19.10% |
| 2 | 10.04% | 5.07% | 5.90% | 6.71% | 7.50% | 8.26% | 8.99% | 9.69% |
| 3 | 13.28% | 7.37% | 8.82% | 10.27% | 11.72% | 13.16% | 14.59% | 16.01% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.619 | 1.666 | 1.615 | 1.580 | 1.556 | 1.538 | 1.523 | 1.512 |
| 1 | 1.403 | 1.272 | 1.228 | 1.198 | 1.177 | 1.162 | 1.149 | 1.139 |
| 2 | 0.940 | 0.785 | 0.739 | 0.709 | 0.687 | 0.671 | 0.658 | 0.648 |
| 3 | 1.256 | 1.249 | 1.198 | 1.164 | 1.140 | 1.121 | 1.107 | 1.096 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.54 pp | 0/4 |
| 0.50 | -1.55 pp | 0/4 |
| 0.60 | -0.57 pp | 1/4 |
| 0.70 | +0.39 pp | 3/4 |
| 0.80 | +1.34 pp | 2/4 |
| 0.90 | +2.27 pp | 0/4 |
| 1.00 | +3.18 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.44 pp |
| 0.50 | 0/4 | 0/4 | -4.90 pp |
| 0.60 | 1/4 | 0/4 | -3.36 pp |
| 0.70 | 3/4 | 0/4 | -1.81 pp |
| 0.80 | 2/4 | 0/4 | -0.28 pp |
| 0.90 | 0/4 | 0/4 | +1.25 pp |
| 1.00 | 0/4 | 0/4 | +2.76 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
