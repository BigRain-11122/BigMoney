# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5310 bars x 1565 names, 2005-02-23..2026-12-25, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 14.92% | -4.29% (19.20..-9.65) | +2.33pp | +12.59pp | 0.92 | 17.4% |
| 5 | 15.65% | -1.40% (17.04..-5.09) | +2.91pp | +12.74pp | 1.01 | 16.3% |
| 8 | 14.82% | -1.27% (16.09..-2.84) | +0.11pp | +14.71pp | 0.99 | 15.8% |
| 12 | 14.28% | 0.07% (14.21..-1.46) | +0.99pp | +13.29pp | 0.99 | 15.2% |

Verdict: **WIDTH_SIGN_DIFFERS_FROM_NOISE**
rank corr(width, CAGR): real -0.8 / null 1.0

Reading: the real score's width direction differs from the signal-free book's, so the direction is not purely diversification arithmetic on this panel.

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
