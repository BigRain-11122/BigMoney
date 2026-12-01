# Width axis resolution floor (r1355 bm-c)

Face: `results/etf_book_width_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --width`; source face `results/etf_book_phase_atlas.json`; cutoff 2026-11-30.

r1350 could quote the cadence and not the width. This is how big a width move would have to be to be quotable.

| width | cadences | median CAGR | by cadence |
|---|---|---|---|
| 3 | 3 | +8.765pp | R10 +10.50, R20 +8.77, R40 +6.66 |
| 5 | 3 | +8.970pp | R10 +11.02, R20 +8.97, R40 +7.62 |
| 8 | 3 | +9.870pp | R10 +11.51, R20 +9.87, R40 +7.76 |
| 12 | 3 | +9.080pp | R10 +10.96, R20 +9.08, R40 +7.19 |

Fit: **+0.0493pp per name**, r2 0.160 over 4 widths. Ruler = **6.76pp**. Names of runway needed = **137.03**, i.e. width **140.03** (widest priced rung 20).

Verdict: **DIRECTION_NOT_A_SIZE**

| cadence | rung | step | up |
|---|---|---|---|
| R10 | 3 -> 5 | +0.520pp | yes |
| R10 | 5 -> 8 | +0.490pp | yes |
| R10 | 8 -> 12 | -0.545pp | no |
| R20 | 3 -> 5 | +0.205pp | yes |
| R20 | 5 -> 8 | +0.900pp | yes |
| R20 | 8 -> 12 | -0.790pp | no |
| R40 | 3 -> 5 | +0.960pp | yes |
| R40 | 5 -> 8 | +0.145pp | yes |
| R40 | 8 -> 12 | -0.570pp | no |

Cross-check on `etf_capacity_frontier.json` (its own engine, its own universe, cutoff None): sign flips between cadences = **True**.

| cadence | ladder (median CAGR %) |
|---|---|
| R10 | N5 +19.72, N8 +19.41 |
| R20 | N5 +15.56, N8 +15.00, N12 +14.03, N20 +12.64 |
| R40 | N5 +10.04, N8 +10.71, N12 +11.28, N20 +11.32 |

- 9 rungs over 4 widths (need >= 4)
- 6 of 9 rungs point up (sign agreement 0.667; floor 0.75) -- a line through a hill has a slope, so the sign test runs first
- peak width 8 with turnover inside the tested grid = True
- slope +0.0493pp per name, r2 0.160 on 4 widths
- ruler = median cell band 6.76pp; names of runway required = 137.03
- width required = 140.0 (thinnest tested 3 + runway; widest PRICED rung = 20)
- the whole ladder spans 0.315pp = 0.047 of the ruler
- the rungs disagree about the sign, so no single number of names buys the ruler: width is a trade (CAGR against capacity), not a resolution knob
- cross-check on the capacity face's own engine (7 rungs, 0.429 up): sign flips between cadences = True -- a hill that a second engine cannot reproduce is a panel artefact, not a property of width
