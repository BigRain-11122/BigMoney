# Buffer axis resolution floor (r1354 bm-c)

Face: `results/etf_book_buffer_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --floor`; cutoff 2026-12-07.

The family retired as 'unmeasurable at every strength'. This face is the size of that sentence.

| arm | k | median delta | median band | resolvable share | label |
|---|---|---|---|---|---|
| buffer_k02 | 0.02 | +0.025pp | 6.878pp | 0.000 | NOT-SEPARABLE |
| buffer_k05 | 0.05 | +0.020pp | 6.729pp | 0.000 | NOT-SEPARABLE |
| buffer_k10 | 0.10 | +0.087pp | 6.574pp | 0.000 | NOT-SEPARABLE |
| buffer_k20 | 0.20 | +0.188pp | 6.363pp | 0.000 | NOT-SEPARABLE |
| buffer_k40 | 0.40 | +0.562pp | 6.302pp | 0.000 | NOT-SEPARABLE |

Fit (with the k=0 identity as one of its points): **+1.398pp per unit k**, intercept **-0.032pp** = -0.5% of the ruler (anchor band 5%), r2 0.968, 6 points. Ruler = **6.69pp**. k needed to reach the ruler = **4.811**.

The intercept is free in that fit, so here is the same slope pinned through the identity: k = **4.788**, which reads **UNREACHABLE_BY_CONSTRUCTION**. The answer does not need the line to float off the anchor.


Verdict: **UNREACHABLE_BY_CONSTRUCTION**

- slope +1.398pp per unit k, r2 0.968 on 5 arms + the k=0 identity
- ruler = baseline median cell band 6.69pp (a median effect that size is the floor)
- k required to reach the floor = 4.81
- the whole axis spans 0.537pp = 0.080 of the ruler (flag if >= 0.25)
- k=4.81 sits past k=1, which is 'never trade': this design cannot resolve the axis at any setting that is still a buffer
