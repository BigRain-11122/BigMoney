# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5296 bars x 1548 names, 2005-02-23..2026-12-07, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 428.52% | -73.36% |
| 5 | 362.31% | -71.37% |
| 8 | 306.62% | -69.20% |
| 12 | 259.44% | -66.66% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 428.52% | 259.44% | -169.08pp | DETECTED |
| 1.0 | 50% | 48.96% | 37.65% | -11.31pp | DETECTED |
| 2.0 | 20% | 21.45% | 18.24% | -3.21pp | DETECTED |
| 4.0 | 6% | 13.31% | 6.77% | -6.54pp | DETECTED |
| 8.0 | 2% | 8.33% | 3.81% | -4.52pp | DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the ladder ran out before the ruler did: at the noisiest level sampled (oracle 2% of the score's variance) the by-construction gap is still only 4.52pp and the sign is still read correctly. So this ruler demonstrably sees a 4.52pp width effect; its true floor is somewhere BELOW that and is not measured here -- extend the ladder before quoting a floor.

**Against the published book:** the real book's 0.62pp gap is SMALLER than the 4.52pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
