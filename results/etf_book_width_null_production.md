# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5293 bars x 1541 names, 2005-02-23..2026-12-02, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 15.03% | 0.90% (14.12..-2.09) | +7.78pp | +7.25pp | 0.92 | 17.4% |
| 5 | 15.83% | 1.55% (14.28..-2.68) | +4.76pp | +11.07pp | 1.02 | 16.4% |
| 8 | 15.02% | 0.95% (14.06..-1.51) | +2.41pp | +12.61pp | 1.00 | 15.9% |
| 12 | 14.38% | 0.52% (13.86..-0.83) | +3.64pp | +10.74pp | 0.99 | 15.2% |

Verdict: **WIDTH_SIGN_IS_THE_NOISE_SIGN**
rank corr(width, CAGR): real -0.8 / null -0.4

Reading: the width direction here is the direction a signal-free book has, so this panel cannot credit it to the score; the honest output is 'needs its own null', never 'confirmed' (E276 rule 3).

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
