# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5299 bars x 1549 names, 2005-02-23..2026-12-10, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 15.03% | 0.37% (14.66..-3.86) | +7.21pp | +7.82pp | 0.92 | 17.4% |
| 5 | 15.75% | -0.41% (16.16..-1.84) | +1.54pp | +14.21pp | 1.01 | 16.4% |
| 8 | 14.93% | 0.43% (14.49..-1.99) | +2.41pp | +12.52pp | 0.99 | 15.8% |
| 12 | 14.33% | 0.56% (13.77..-0.74) | +2.48pp | +11.85pp | 0.99 | 15.2% |

Verdict: **WIDTH_SIGN_DIFFERS_FROM_NOISE**
rank corr(width, CAGR): real -0.8 / null 0.8

Reading: the real score's width direction differs from the signal-free book's, so the direction is not purely diversification arithmetic on this panel.

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
