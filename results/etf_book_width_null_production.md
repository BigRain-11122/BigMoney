# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5292 bars x 1539 names, 2005-02-23..2026-12-01, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 15.00% | 2.21% (12.80..-4.23) | +4.93pp | +10.07pp | 0.92 | 17.5% |
| 5 | 15.79% | 1.00% (14.79..-2.75) | +5.19pp | +10.60pp | 1.01 | 16.4% |
| 8 | 14.97% | 0.89% (14.09..-1.78) | +2.71pp | +12.26pp | 0.99 | 15.9% |
| 12 | 14.34% | -0.01% (14.36..-1.11) | +2.39pp | +11.95pp | 0.99 | 15.2% |

Verdict: **WIDTH_SIGN_IS_THE_NOISE_SIGN**
rank corr(width, CAGR): real -0.8 / null -1.0

Reading: the width direction here is the direction a signal-free book has, so this panel cannot credit it to the score; the honest output is 'needs its own null', never 'confirmed' (E276 rule 3).

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
