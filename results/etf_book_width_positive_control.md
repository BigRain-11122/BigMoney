# ETF book: can the width ruler see an effect that must be there?

Control = rank by each name's own next-20-bar return (perfect foresight, not tradeable).
Panel 5295 bars x 1545 names, 2005-02-23..2026-12-04, cadence 20, toll 10bp.

| width | oracle CAGR | anti-oracle CAGR |
|---|---|---|
| 3 | 433.57% | -73.02% |
| 5 | 366.44% | -71.01% |
| 8 | 310.05% | -68.82% |
| 12 | 261.74% | -66.27% |

| noise lambda | signal share | CAGR@3 | CAGR@12 | gap (12-3) | sign read? |
|---|---|---|---|---|
| 0.0 | 100% | 433.57% | 261.74% | -171.83pp | DETECTED |
| 1.0 | 50% | 49.55% | 36.01% | -13.54pp | DETECTED |
| 2.0 | 20% | 24.34% | 17.37% | -6.97pp | DETECTED |
| 4.0 | 6% | 11.77% | 9.13% | -2.64pp | DETECTED |
| 8.0 | 2% | 4.81% | 4.36% | -0.45pp | DETECTED |

**RULER_SEES_BOTH_DIRECTIONS** — oracle recovers DETECTED (rank corr -1.0), anti-oracle recovers DETECTED (rank corr 1.0).

**Resolution:** the ladder ran out before the ruler did: at the noisiest level sampled (oracle 2% of the score's variance) the by-construction gap is still only 0.45pp and the sign is still read correctly. So this ruler demonstrably sees a 0.45pp width effect; its true floor is somewhere BELOW that and is not measured here -- extend the ladder before quoting a floor.

**Against the published book:** the real book's 0.70pp gap is at or above the 0.45pp this ruler was shown to read in the control, so a verdict about the real pair is a statement about the book rather than about a blind instrument -- the ruler is sensitive enough to have seen a difference of that size
