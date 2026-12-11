# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5299 bars x 1549 names, 2005-02-23..2026-12-10, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 449.22% | -73.89% |
| 5 | 379.48% | -71.93% |
| 8 | 321.33% | -69.82% |
| 12 | 270.01% | -67.34% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 449.22% | 270.01% | -179.21pp | DETECTED |
| 1.0 | 50% | 41.24% | 39.71% | -1.53pp | DETECTED |
| 2.0 | 20% | 19.08% | 19.66% | +0.58pp | NOT_DETECTED |
| 4.0 | 6% | 8.49% | 9.96% | +1.47pp | NOT_DETECTED |
| 8.0 | 2% | 3.93% | 5.53% | +1.60pp | NOT_DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the width sign is still read correctly when the oracle carries only 50% of the score's variance, where the by-construction gap is 1.53pp; past that the ruler returns no sign. So the smallest width effect this ruler can see on this panel is about 1.53pp -- anything under it cannot be called an absence.

**Against the published book:** the real book's 0.70pp gap is SMALLER than the 1.53pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
