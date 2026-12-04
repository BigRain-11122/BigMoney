# ETF book: does the width sign survive a signal-free book on the same panel?

Panel 5295 bars x 1545 names, 2005-02-23..2026-12-04, cadence 20, toll 10bp. Real score vs 6 seeded
random scores on the same eligibility mask.

| width | real CAGR | null median (min..max) | real-null | real - best null | real Sharpe | real vol |
|---|---|---|---|---|---|
| 3 | 15.12% | -0.45% (15.57..-5.89) | +3.41pp | +11.71pp | 0.93 | 17.4% |
| 5 | 15.83% | 0.89% (14.95..-2.58) | +4.89pp | +10.94pp | 1.02 | 16.4% |
| 8 | 15.06% | 1.37% (13.69..-1.47) | +4.65pp | +10.41pp | 1.00 | 15.8% |
| 12 | 14.42% | 1.84% (12.58..0.32) | +5.64pp | +8.78pp | 1.00 | 15.2% |

Verdict: **WIDTH_SIGN_DIFFERS_FROM_NOISE**
rank corr(width, CAGR): real -0.8 / null 1.0

Reading: the real score's width direction differs from the signal-free book's, so the direction is not purely diversification arithmetic on this panel.

The null is an estimate: its per-seed range is published, and the last money column is the gap to its BEST draw (not its median).

Cross-rule check (r1291: a width difference means nothing until the leverage rule is fixed): RULES_DISAGREE_ON_THE_WIDTH_SIGN

The book in force is width 5; this face does not change it.
