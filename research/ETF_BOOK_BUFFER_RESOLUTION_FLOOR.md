# Buffer axis resolution floor (r1354 bm-c)

Face: `results/etf_book_buffer_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --floor`; cutoff 2026-12-04.

The family retired as 'unmeasurable at every strength'. This face is the size of that sentence.

| arm | k | median delta | median band | resolvable share | label |
|---|---|---|---|---|---|
| buffer_k02 | 0.02 | +0.460pp | 6.776pp | 0.000 | NOT-SEPARABLE |
| buffer_k05 | 0.05 | +0.050pp | 6.646pp | 0.000 | REJECT |
| buffer_k10 | 0.10 | +0.048pp | 6.691pp | 0.000 | REJECT |
| buffer_k20 | 0.20 | +0.195pp | 6.548pp | 0.000 | REJECT |
| buffer_k40 | 0.40 | +0.617pp | 6.260pp | 0.000 | NOT-SEPARABLE |

Fit (with the k=0 identity as one of its points): **+1.110pp per unit k**, intercept **+0.086pp** = 1.3% of the ruler (anchor band 5%), r2 0.435, 6 points. Ruler = **6.49pp**. k needed to reach the ruler = **5.77**.

The intercept is free in that fit, so here is the same slope pinned through the identity: k = **5.848**, which reads **UNREACHABLE_BY_CONSTRUCTION**. The answer does not need the line to float off the anchor.


Verdict: **UNREACHABLE_BY_CONSTRUCTION**

- slope +1.110pp per unit k, r2 0.435 on 5 arms + the k=0 identity
- ruler = baseline median cell band 6.49pp (a median effect that size is the floor)
- k required to reach the floor = 5.77
- the whole axis spans 0.157pp = 0.024 of the ruler (flag if >= 0.25)
- k=5.77 sits past k=1, which is 'never trade': this design cannot resolve the axis at any setting that is still a buffer
