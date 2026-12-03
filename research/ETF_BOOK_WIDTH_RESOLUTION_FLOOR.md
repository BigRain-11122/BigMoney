# Width axis resolution floor (r1355 bm-c)

Face: `results/etf_book_width_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --width`; source face `results/etf_book_phase_atlas.json`; cutoff 2026-12-02.

r1350 could quote the cadence and not the width. This is how big a width move would have to be to be quotable.

| width | cadences | median CAGR | by cadence |
|---|---|---|---|
| 3 | 3 | +8.800pp | R10 +10.54, R20 +8.80, R40 +6.73 |
| 5 | 3 | +9.040pp | R10 +11.07, R20 +9.04, R40 +7.67 |
| 8 | 3 | +9.930pp | R10 +11.54, R20 +9.93, R40 +7.82 |
| 12 | 3 | +9.165pp | R10 +10.97, R20 +9.16, R40 +7.25 |

Fit: **+0.0538pp per name**, r2 0.186 over 4 widths. Ruler = **6.79pp**. Names of runway needed = **126.25**, i.e. width **129.25** (widest priced rung 20).

Verdict: **DIRECTION_NOT_A_SIZE**

| cadence | rung | step | up |
|---|---|---|---|
| R10 | 3 -> 5 | +0.540pp | yes |
| R10 | 5 -> 8 | +0.470pp | yes |
| R10 | 8 -> 12 | -0.570pp | no |
| R20 | 3 -> 5 | +0.240pp | yes |
| R20 | 5 -> 8 | +0.890pp | yes |
| R20 | 8 -> 12 | -0.765pp | no |
| R40 | 3 -> 5 | +0.940pp | yes |
| R40 | 5 -> 8 | +0.150pp | yes |
| R40 | 8 -> 12 | -0.565pp | no |

Cross-check on `etf_capacity_frontier.json` (its own engine, its own universe, cutoff None): sign flips between cadences = **True**.

| cadence | ladder (median CAGR %) |
|---|---|
| R10 | N5 +19.72, N8 +19.41 |
| R20 | N5 +15.56, N8 +15.00, N12 +14.03, N20 +12.64 |
| R40 | N5 +10.04, N8 +10.71, N12 +11.28, N20 +11.32 |

- 9 rungs over 4 widths (need >= 4)
- 6 of 9 rungs point up (sign agreement 0.667; floor 0.75) -- a line through a hill has a slope, so the sign test runs first
- peak width 8 with turnover inside the tested grid = True
- slope +0.0538pp per name, r2 0.186 on 4 widths
- ruler = median cell band 6.79pp; names of runway required = 126.25
- width required = 129.3 (thinnest tested 3 + runway; widest PRICED rung = 20)
- the whole ladder spans 0.365pp = 0.054 of the ruler
- the rungs disagree about the sign, so no single number of names buys the ruler: width is a trade (CAGR against capacity), not a resolution knob
- cross-check on the capacity face's own engine (7 rungs, 0.429 up): sign flips between cadences = True -- a hill that a second engine cannot reproduce is a panel artefact, not a property of width
