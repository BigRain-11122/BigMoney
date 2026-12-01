# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5292 bars x 1539 names, 2005-02-23..2026-12-01, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 435.62% | -73.15% |
| 5 | 368.09% | -71.13% |
| 8 | 311.55% | -68.94% |
| 12 | 262.66% | -66.38% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 435.62% | 262.66% | -172.96pp | DETECTED |
| 1.0 | 50% | 47.74% | 34.84% | -12.90pp | DETECTED |
| 2.0 | 20% | 19.52% | 16.10% | -3.42pp | DETECTED |
| 4.0 | 6% | 7.03% | 8.41% | +1.38pp | NOT_DETECTED |
| 8.0 | 2% | 0.90% | 3.38% | +2.48pp | NOT_DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the width sign is still read correctly when the oracle carries only 20% of the score's variance, where the by-construction gap is 3.42pp; past that the ruler returns no sign. So the smallest width effect this ruler can see on this panel is about 3.42pp -- anything under it cannot be called an absence.

**Against the published book:** the real book's 0.66pp gap is SMALLER than the 3.42pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
