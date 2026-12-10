# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5298 bars x 1548 names, 2005-02-23..2026-12-09, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 15.02% | -0.57% (15.60..-6.07) | +13.39pp | +1.63pp | 0.92 | 17.4% |
| 5 | 15.80% | 0.39% (15.42..-4.80) | +12.17pp | +3.63pp | 1.02 | 16.4% |
| 8 | 15.01% | -0.21% (15.23..-2.11) | +10.18pp | +4.83pp | 1.00 | 15.8% |
| 12 | 14.40% | 0.23% (14.17..-2.80) | +7.29pp | +7.11pp | 1.00 | 15.2% |

Verdict: **WIDTH_SIGN_DIFFERS_FROM_NOISE**
rank corr(width, CAGR): real -0.8 / null 0.4

Reading: the real score's width direction differs from the signal-free book's, so the direction is not purely diversification arithmetic on this panel.

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
