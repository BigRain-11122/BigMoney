# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5310 bars x 1565 names, 2005-02-23..2026-12-25, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 434.39% | -73.65% |
| 5 | 366.78% | -71.66% |
| 8 | 310.73% | -69.41% |
| 12 | 262.04% | -66.92% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 434.39% | 262.04% | -172.35pp | DETECTED |
| 1.0 | 50% | 40.90% | 34.50% | -6.40pp | DETECTED |
| 2.0 | 20% | 12.53% | 14.17% | +1.64pp | NOT_DETECTED |
| 4.0 | 6% | 2.63% | 6.36% | +3.73pp | NOT_DETECTED |
| 8.0 | 2% | -0.17% | 2.31% | +2.48pp | NOT_DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the width sign is still read correctly when the oracle carries only 50% of the score's variance, where the by-construction gap is 6.40pp; past that the ruler returns no sign. So the smallest width effect this ruler can see on this panel is about 6.40pp -- anything under it cannot be called an absence.

**Against the published book:** the real book's 0.64pp gap is SMALLER than the 6.40pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
