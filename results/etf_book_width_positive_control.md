# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5293 bars x 1541 names, 2005-02-23..2026-12-02, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 435.24% | -73.13% |
| 5 | 367.65% | -71.11% |
| 8 | 310.90% | -68.94% |
| 12 | 262.17% | -66.38% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 435.24% | 262.17% | -173.07pp | DETECTED |
| 1.0 | 50% | 40.04% | 39.73% | -0.31pp | DETECTED |
| 2.0 | 20% | 21.00% | 18.80% | -2.20pp | DETECTED |
| 4.0 | 6% | 5.81% | 10.41% | +4.60pp | NOT_DETECTED |
| 8.0 | 2% | 1.25% | 5.58% | +4.33pp | NOT_DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the width sign is still read correctly when the oracle carries only 20% of the score's variance, where the by-construction gap is 2.20pp; past that the ruler returns no sign. So the smallest width effect this ruler can see on this panel is about 2.20pp -- anything under it cannot be called an absence.

**Against the published book:** the real book's 0.65pp gap is SMALLER than the 2.20pp gap this ruler was shown to read in the control, so a real-book verdict that the widths are not separable cannot be told apart from the ruler's own blindness at that size -- it is not evidence of 'no width effect'
