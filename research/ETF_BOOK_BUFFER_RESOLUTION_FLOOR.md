# Buffer axis resolution floor (r1354 bm-c)

Face: `results/etf_book_buffer_resolution_floor.json`; script: `scripts/etf_book_phase_atlas_arms.py --floor`; cutoff 2026-11-27.

The family retired as 'unmeasurable at every strength'. This face is the size of that sentence.

| arm | k | median delta | median band | resolvable share | label |
|---|---|---|---|---|---|
| buffer_k02 | 0.02 | -0.010pp | 7.141pp | 0.000 | NOT-SEPARABLE |
| buffer_k05 | 0.05 | +0.545pp | 6.690pp | 0.000 | NOT-SEPARABLE |
| buffer_k20 | 0.20 | +0.222pp | 6.275pp | 0.000 | NOT-SEPARABLE |
| buffer_k40 | 0.40 | +0.292pp | 6.310pp | 0.000 | NOT-SEPARABLE |

Fit (with the k=0 identity as one of its points): **+0.423pp per unit k**, intercept **+0.153pp** = 2.3% of the ruler (anchor band 5%), r2 0.096, 5 points. Ruler = **6.68pp**. k needed to reach the ruler = **15.422**.

The intercept is free in that fit, so here is the same slope pinned through the identity: k = **15.784**, which reads **UNREACHABLE_BY_CONSTRUCTION**. The answer does not need the line to float off the anchor.


Verdict: **UNREACHABLE_BY_CONSTRUCTION**

- slope +0.423pp per unit k, r2 0.096 on 4 arms + the k=0 identity
- ruler = baseline median cell band 6.68pp (a median effect that size is the floor)
- k required to reach the floor = 15.42
- the whole axis spans 0.302pp = 0.045 of the ruler (flag if >= 0.25)
- k=15.42 sits past k=1, which is 'never trade': this design cannot resolve the axis at any setting that is still a buffer
