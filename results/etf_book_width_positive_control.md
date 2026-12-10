# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5298 bars x 1548 names, 2005-02-23..2026-12-09, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 446.46% | -73.91% |
| 5 | 377.21% | -71.93% |
| 8 | 319.46% | -69.81% |
| 12 | 268.75% | -67.33% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 446.46% | 268.75% | -177.71pp | DETECTED |
| 1.0 | 50% | 49.61% | 37.95% | -11.66pp | DETECTED |
| 2.0 | 20% | 21.22% | 18.27% | -2.95pp | DETECTED |
| 4.0 | 6% | 12.41% | 6.21% | -6.20pp | DETECTED |
| 8.0 | 2% | 7.47% | 3.20% | -4.27pp | DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the ladder ran out before the ruler did: at the noisiest level sampled (oracle 2% of the score's variance) the by-construction gap is still only 4.27pp and the sign is still read correctly. So this ruler demonstrably sees a 4.27pp width effect; its true floor is somewhere BELOW that and is not measured here -- extend the ladder before quoting a floor.

**Against the published book:** the real book's 0.62pp gap is SMALLER than the 4.27pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
