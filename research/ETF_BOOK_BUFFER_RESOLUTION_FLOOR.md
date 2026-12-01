# Buffer axis resolution floor (r1354 bm-c)

Face: `results/etf_book_buffer_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --floor`; cutoff 2026-11-30.

The family retired as 'unmeasurable at every strength'. This face is the size of that sentence.

| arm | k | median delta | median band | resolvable share | label |
|---|---|---|---|---|---|
| buffer_k02 | 0.02 | +0.007pp | 6.736pp | 0.000 | NOT-SEPARABLE |
| buffer_k05 | 0.05 | +0.080pp | 6.696pp | 0.000 | NOT-SEPARABLE |
| buffer_k10 | 0.10 | +0.230pp | 6.643pp | 0.000 | NOT-SEPARABLE |
| buffer_k20 | 0.20 | +0.715pp | 6.533pp | 0.000 | NOT-SEPARABLE |

Fit (with the k=0 identity as one of its points): **+3.673pp per unit k**, intercept **-0.065pp** = -1.0% of the ruler (anchor band 5%), r2 0.964, 5 points. Ruler = **6.76pp**. k needed to reach the ruler = **1.859**.

The intercept is free in that fit, so here is the same slope pinned through the identity: k = **1.841**, which reads **UNREACHABLE_BY_CONSTRUCTION**. The answer does not need the line to float off the anchor.


Verdict: **UNREACHABLE_BY_CONSTRUCTION**

- slope +3.673pp per unit k, r2 0.964 on 4 arms + the k=0 identity
- ruler = baseline median cell band 6.76pp (a median effect that size is the floor)
- k required to reach the floor = 1.86
- the whole axis spans 0.708pp = 0.105 of the ruler (flag if >= 0.25)
- k=1.86 sits past k=1, which is 'never trade': this design cannot resolve the axis at any setting that is still a buffer
