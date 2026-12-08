# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5296 bars x 1548 names, 2005-02-23..2026-12-07, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 14.84% | -0.78% (15.62..-6.05) | +13.09pp | +1.75pp | 0.91 | 17.4% |
| 5 | 15.63% | 0.18% (15.45..-4.86) | +11.80pp | +3.83pp | 1.01 | 16.4% |
| 8 | 14.83% | -0.44% (15.27..-2.24) | +9.90pp | +4.93pp | 0.99 | 15.9% |
| 12 | 14.22% | 0.07% (14.14..-2.91) | +7.05pp | +7.17pp | 0.99 | 15.2% |

Verdict: **WIDTH_SIGN_DIFFERS_FROM_NOISE**
rank corr(width, CAGR): real -0.8 / null 0.4

Reading: the real score's width direction differs from the signal-free book's, so the direction is not purely diversification arithmetic on this panel.

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
