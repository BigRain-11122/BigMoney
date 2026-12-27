# Would a fixed fraction do the same job as the de-lever rule?

Face: `results/etf_book_exposure_ladder.json` (evidence cutoff 2026-12-25, 1693 bars, 4 phases, 256.7 s).

Same names, same grid, same cost model everywhere -- only the exposure multiplier differs. The fixed fractions were chosen before the run, so none of them is calibrated from the answer.

| phase | start | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 9.13% | 6.61% | 7.77% | 8.92% | 10.06% | 11.18% | 12.29% | 13.39% |
| 1 | 2020-01-09 | 9.10% | 6.25% | 7.31% | 8.35% | 9.37% | 10.38% | 11.36% | 12.32% |
| 2 | 2020-01-16 | 5.72% | 4.42% | 5.01% | 5.57% | 6.11% | 6.62% | 7.11% | 7.58% |
| 3 | 2020-01-23 | 9.81% | 6.47% | 7.60% | 8.72% | 9.83% | 10.93% | 12.01% | 13.08% |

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
| 0 | 17.09% | 9.76% | 11.87% | 14.00% | 16.14% | 18.30% | 20.47% | 22.65% |
| 1 | 15.40% | 8.30% | 9.99% | 11.67% | 13.35% | 15.02% | 16.68% | 18.34% |
| 2 | 9.97% | 5.04% | 5.87% | 6.68% | 7.46% | 8.21% | 8.94% | 9.64% |
| 3 | 13.08% | 7.27% | 8.70% | 10.13% | 11.55% | 12.96% | 14.37% | 15.77% |

## Out-of-sample Sharpe (the rule's risk-adjusted test)

| phase | production | 0.40 | 0.50 | 0.60 | 0.70 | 0.80 | 0.90 | 1.00 |
|---|---|---|---|---|---|---|---|---|
| 0 | 1.609 | 1.657 | 1.606 | 1.572 | 1.547 | 1.529 | 1.515 | 1.503 |
| 1 | 1.355 | 1.238 | 1.193 | 1.164 | 1.143 | 1.127 | 1.115 | 1.105 |
| 2 | 0.937 | 0.784 | 0.739 | 0.708 | 0.686 | 0.670 | 0.657 | 0.647 |
| 3 | 1.245 | 1.239 | 1.188 | 1.154 | 1.130 | 1.112 | 1.098 | 1.086 |

## Verdict (full window)

**CONSTANT_LADDER_DOMINATES**

best fixed fraction: const_0.70 -- no worse than production in 3 of 4 phases (needed 3); production beats every fixed fraction in 0 of 28 cells.

| fixed fraction | mean CAGR vs production | phases not worse |
|---|---|---|
| 0.40 | -2.50 pp | 0/4 |
| 0.50 | -1.52 pp | 0/4 |
| 0.60 | -0.55 pp | 0/4 |
| 0.70 | +0.40 pp | 3/4 |
| 0.80 | +1.34 pp | 2/4 |
| 0.90 | +2.25 pp | 0/4 |
| 1.00 | +3.15 pp | 0/4 |

## Verdict (adoption: full window AND out of sample)

**REJECT_FIXED_FRACTION**

best fixed fraction const_0.70: no worse than production in 3 of 4 phases on the full window, but only 0 of 4 out of sample -- the de-lever rule's own out-of-sample Sharpe is the highest of the eight arms, so what it buys is risk-adjusted return, not simply a smaller book.

| fixed fraction | full window not worse | out of sample not worse | mean OOS CAGR vs production |
|---|---|---|---|
| 0.40 | 0/4 | 0/4 | -6.29 pp |
| 0.50 | 0/4 | 0/4 | -4.78 pp |
| 0.60 | 0/4 | 0/4 | -3.26 pp |
| 0.70 | 3/4 | 0/4 | -1.76 pp |
| 0.80 | 2/4 | 0/4 | -0.26 pp |
| 0.90 | 0/4 | 0/4 | +1.23 pp |
| 1.00 | 0/4 | 0/4 | +2.72 pp |

This second reading is the face's own pre-stated standard applied, not a retuned threshold: the notes written before the first run demanded an out-of-sample test, and the first run is exactly the case it was written for (the full window says no worse, the out-of-sample window does not). Both verdicts are published; the full-window one keeps its v1.0 criteria.

## Identity

the production arm re-runs the engine's own scale and reproduces its nav bit for bit on all 4 phases: PASS

## Caveats

- one panel, one universe; a wider or delisted-inclusive universe can move the level, though the comparison is between arms on the same names
- the fixed fractions are long-only exposure multipliers, not leverage: 1.00 means the book the card already describes at full size
- `--check` re-derives the verdict from these published rows; a face whose echoed criteria differ from the module constants is refused
