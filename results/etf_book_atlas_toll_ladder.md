# ETF book atlas -- the toll ladder

**NOT QUOTABLE: the 12-cell ordering never clears its own phase noise at any of the 5 toll rungs -- the spread is already 6.17pp against a 6.89pp band at zero cost, so the ordering sits below its own noise before any toll is charged.**

## Toll ladder (buffer k=0)

| toll bp | spread pp | band pp | clears | argmax | cadence eff | width eff |
|---|---|---|---|---|---|---|
| 0 | 6.17 | 6.89 | no | n8/R10 | +5.27 | +0.21 |
| 5 | 5.33 | 6.87 | no | n8/R10 | +4.43 | +0.32 |
| 10 | 4.50 | 6.84 | no | n8/R10 | +3.62 | +0.42 |
| 20 | 2.88 | 6.79 | no | n8/R10 | +1.98 | +0.59 |
| 40 | 2.75 | 6.50 | no | n8/R20 | -1.30 | +1.04 |

verdict: **ORDERING_NEVER_CLEARS_ITS_BAND**

- spread falls from 6.17pp at 0bp to 2.75pp at 40bp (rank corr -1.000)
- median cell band stays 6.89 -> 6.50pp across the same rungs (band is not the mover)
- at the production toll (8bp) interpolated spread 4.84pp vs band 6.85pp
- the FAST cadence is worth +5.27pp at 0bp and -1.30pp at 40bp -- the ranking of the cadence knob inverts at 40bp/side
- the width knob moves the other way: +0.21 -> +1.04pp (rank corr +1.000), i.e. wider is worth more as the toll rises
- no rung clears its own band: at zero cost the spread is already 6.17pp against a 6.89pp band, so the ordering never rose above its own noise -- the toll only narrows it further (2.75pp at 40bp)

## Buffer ladder (production toll 10bp/side)

| buffer k | spread pp | band pp | clears |
|---|---|---|---|
| 0.00 | 4.50 | 6.84 | no |
| 0.02 | 4.35 | 6.80 | no |
| 0.05 | 4.46 | 6.49 | no |
| 0.10 | 5.38 | 6.37 | no |
| 0.20 | 5.29 | 6.32 | no |
| 0.30 | 6.25 | 5.89 | yes |
| 0.40 | 5.80 | 6.09 | no |

verdict: **SINGLE_RUNG_CROSSING_IS_ONE_DRAW**

- 1 of 7 buffer strengths clear the band (one draw in 7 if the label were coin-flip)
- spread drifts up with k (rank corr 0.821) but only 1 rung ever clears the band, so the correlation is carried by rungs that never clear it
- band is flat (5.89 .. 6.84pp), so the label moves on spread alone
- a strength ladder whose only crossing is non-monotone is the r1325 single-arm reading again: the ladder, not the arm, is the ruler

## Excluded (moves two knobs at once)
- etf_book_phase_atlas_buffer_k05_cost05.json -- moves two knobs at once (cost=0.00050 k=0.050): not a rung of a one-dimensional ladder
- etf_book_phase_atlas_buffer_k05_cost20.json -- moves two knobs at once (cost=0.00200 k=0.050): not a rung of a one-dimensional ladder
