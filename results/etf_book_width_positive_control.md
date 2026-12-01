# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5291 bars x 1538 names, 2005-02-23..2026-11-30, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 431.88% | -73.29% |
| 5 | 364.82% | -71.29% |
| 8 | 308.97% | -69.10% |
| 12 | 261.00% | -66.53% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 431.88% | 261.00% | -170.88pp | DETECTED |
| 1.0 | 50% | 51.01% | 39.90% | -11.11pp | DETECTED |
| 2.0 | 20% | 23.06% | 19.98% | -3.08pp | DETECTED |
| 4.0 | 6% | 10.46% | 11.98% | +1.52pp | NOT_DETECTED |
| 8.0 | 2% | 6.57% | 7.42% | +0.85pp | NOT_DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the width sign is still read correctly when the oracle carries only 20% of the score's variance, where the by-construction gap is 3.08pp; past that the ruler returns no sign. So the smallest width effect this ruler can see on this panel is about 3.08pp -- anything under it cannot be called an absence.

**Against the published book:** the real book's 1.27pp gap is SMALLER than the 3.08pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
