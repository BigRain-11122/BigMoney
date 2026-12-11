# ETF book atlas -- the toll ladder

**NOT QUOTABLE: the 12-cell ordering never clears its own phase noise at any of the 5 toll rungs -- the spread is already 6.43pp against a 6.78pp band at zero cost, so the ordering sits below its own noise before any toll is charged.**

## Toll ladder (buffer k=0)

| toll bp | spread pp | band pp | clears | argmax | cadence eff | width eff |
|---|---|---|---|---|---|---|
| 0 | 6.43 | 6.78 | no | n8/R10 | +5.43 | +0.28 |
| 5 | 5.58 | 6.75 | no | n8/R10 | +4.60 | +0.37 |
| 10 | 4.79 | 6.72 | no | n8/R10 | +3.71 | +0.42 |
| 20 | 3.13 | 6.65 | no | n8/R10 | +2.08 | +0.70 |
| 40 | 2.72 | 6.53 | no | n8/R20 | -1.28 | +1.11 |

verdict: **ORDERING_NEVER_CLEARS_ITS_BAND**

- spread falls from 6.43pp at 0bp to 2.72pp at 40bp (rank corr -1.000)
- median cell band stays 6.78 -> 6.53pp across the same rungs (band is not the mover)
- at the production toll (8bp) interpolated spread 5.10pp vs band 6.73pp
- the FAST cadence is worth +5.43pp at 0bp and -1.28pp at 40bp -- the ranking of the cadence knob inverts at 40bp/side
- the width knob moves the other way: +0.28 -> +1.11pp (rank corr +1.000), i.e. wider is worth more as the toll rises
- no rung clears its own band: at zero cost the spread is already 6.43pp against a 6.78pp band, so the ordering never rose above its own noise -- the toll only narrows it further (2.72pp at 40bp)

## Buffer ladder (production toll 10bp/side)

| buffer k | spread pp | band pp | clears |
|---|---|---|---|
| 0.00 | 4.79 | 6.72 | no |
| 0.02 | 4.56 | 6.68 | no |
| 0.05 | 4.64 | 6.56 | no |
| 0.10 | 5.51 | 6.44 | no |
| 0.20 | 5.29 | 6.37 | no |
| 0.30 | 6.25 | 5.89 | yes |
| 0.40 | 6.09 | 6.21 | no |

verdict: **SINGLE_RUNG_CROSSING_IS_ONE_DRAW**

- 1 of 7 buffer strengths clear the band (one draw in 7 if the label were coin-flip)
- spread drifts up with k (rank corr 0.821) but only 1 rung ever clears the band, so the correlation is carried by rungs that never clear it
- band is flat (5.89 .. 6.72pp), so the label moves on spread alone
- a strength ladder whose only crossing is non-monotone is the r1325 single-arm reading again: the ladder, not the arm, is the ruler

## Excluded (moves two knobs at once)
- etf_book_phase_atlas_buffer_k05_cost05.json -- moves two knobs at once (cost=0.00050 k=0.050): not a rung of a one-dimensional ladder
- etf_book_phase_atlas_buffer_k05_cost20.json -- moves two knobs at once (cost=0.00200 k=0.050): not a rung of a one-dimensional ladder
