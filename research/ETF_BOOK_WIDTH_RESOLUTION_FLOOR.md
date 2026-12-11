# Width axis resolution floor (r1355 bm-c)

Face: `results/etf_book_width_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --width`; source face `results/etf_book_phase_atlas.json`; cutoff 2026-12-10.

r1350 could quote the cadence and not the width. This is how big a width move would have to be to be quotable.

| width | cadences | median CAGR | by cadence |
|---|---|---|---|
| 3 | 3 | +8.820pp | R10 +10.69, R20 +8.82, R40 +6.73 |
| 5 | 3 | +9.080pp | R10 +11.13, R20 +9.08, R40 +7.73 |
| 8 | 3 | +9.920pp | R10 +11.52, R20 +9.92, R40 +7.82 |
| 12 | 3 | +9.240pp | R10 +10.96, R20 +9.24, R40 +7.22 |

Fit: **+0.0583pp per name**, r2 0.236 over 4 widths. Ruler = **6.72pp**. Names of runway needed = **115.35**, i.e. width **118.35** (widest priced rung 20).

Verdict: **DIRECTION_NOT_A_SIZE**

| cadence | rung | step | up |
|---|---|---|---|
| R10 | 3 -> 5 | +0.450pp | yes |
| R10 | 5 -> 8 | +0.380pp | yes |
| R10 | 8 -> 12 | -0.555pp | no |
| R20 | 3 -> 5 | +0.260pp | yes |
| R20 | 5 -> 8 | +0.840pp | yes |
| R20 | 8 -> 12 | -0.680pp | no |
| R40 | 3 -> 5 | +1.000pp | yes |
| R40 | 5 -> 8 | +0.090pp | yes |
| R40 | 8 -> 12 | -0.595pp | no |

Cross-check on `etf_capacity_frontier.json` (its own engine, its own universe, cutoff None): sign flips between cadences = **True**.

| cadence | ladder (median CAGR %) |
|---|---|
| R10 | N5 +19.72, N8 +19.41 |
| R20 | N5 +15.56, N8 +15.00, N12 +14.03, N20 +12.64 |
| R40 | N5 +10.04, N8 +10.71, N12 +11.28, N20 +11.32 |

- 9 rungs over 4 widths (need >= 4)
- 6 of 9 rungs point up (sign agreement 0.667; floor 0.75) -- a line through a hill has a slope, so the sign test runs first
- peak width 8 with turnover inside the tested grid = True
- slope +0.0583pp per name, r2 0.236 on 4 widths
- ruler = median cell band 6.72pp; names of runway required = 115.35
- width required = 118.3 (thinnest tested 3 + runway; widest PRICED rung = 20)
- the whole ladder spans 0.420pp = 0.062 of the ruler
- the rungs disagree about the sign, so no single number of names buys the ruler: width is a trade (CAGR against capacity), not a resolution knob
- cross-check on the capacity face's own engine (7 rungs, 0.429 up): sign flips between cadences = True -- a hill that a second engine cannot reproduce is a panel artefact, not a property of width
