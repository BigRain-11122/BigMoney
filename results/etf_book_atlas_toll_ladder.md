# ETF book atlas -- the toll ladder

**NOT QUOTABLE: the 12-cell ordering never clears its own phase noise at any of the 5 toll rungs -- the spread is already 6.53pp against a 6.86pp band at zero cost, so the ordering sits below its own noise before any toll is charged.**

## Toll ladder (buffer k=0)

| toll bp | spread pp | band pp | clears | argmax | cadence eff | width eff |
|---|---|---|---|---|---|---|
| 0 | 6.53 | 6.86 | no | n8/R10 | +5.37 | +0.16 |
| 5 | 6.14 | 6.83 | no | n8/R10 | +4.80 | +0.36 |
| 10 | 4.72 | 6.49 | no | n8/R10 | +3.70 | +0.43 |
| 20 | 3.57 | 6.94 | no | n8/R10 | +2.64 | -0.72 |
| 40 | 2.94 | 6.58 | no | n8/R20 | -1.40 | +0.96 |

verdict: **ORDERING_NEVER_CLEARS_ITS_BAND**

- spread falls from 6.53pp at 0bp to 2.94pp at 40bp (rank corr -1.000)
- median cell band stays 6.86 -> 6.58pp across the same rungs (band is not the mover)
- at the production toll (8bp) interpolated spread 5.29pp vs band 6.63pp
- the FAST cadence is worth +5.37pp at 0bp and -1.40pp at 40bp -- the ranking of the cadence knob inverts at 40bp/side
- the width knob moves the other way: +0.16 -> +0.96pp (rank corr +0.400), i.e. wider is worth more as the toll rises
- no rung clears its own band: at zero cost the spread is already 6.53pp against a 6.86pp band, so the ordering never rose above its own noise -- the toll only narrows it further (2.94pp at 40bp)

## Buffer ladder (production toll 10bp/side)

| buffer k | spread pp | band pp | clears |
|---|---|---|---|
| 0.00 | 4.72 | 6.49 | no |
| 0.02 | 6.23 | 6.72 | no |
| 0.05 | 4.71 | 6.56 | no |
| 0.10 | 5.49 | 6.56 | no |
| 0.20 | 5.91 | 6.38 | no |
| 0.30 | 6.25 | 5.89 | yes |
| 0.40 | 5.75 | 6.03 | no |

verdict: **SINGLE_RUNG_CROSSING_IS_ONE_DRAW**

- 1 of 7 buffer strengths clear the band (one draw in 7 if the label were coin-flip)
- spread has no dose: 4.72 / 6.23 / 4.71 / 5.49 / 5.91 / 6.25 / 5.75 across k=0.00 / 0.02 / 0.05 / 0.10 / 0.20 / 0.30 / 0.40 (rank corr 0.429)
- band is flat (5.89 .. 6.72pp), so the label moves on spread alone
- a strength ladder whose only crossing is non-monotone is the r1325 single-arm reading again: the ladder, not the arm, is the ruler

## Excluded (moves two knobs at once)
- etf_book_phase_atlas_buffer_k05_cost05.json -- moves two knobs at once (cost=0.00050 k=0.050): not a rung of a one-dimensional ladder
- etf_book_phase_atlas_buffer_k05_cost20.json -- moves two knobs at once (cost=0.00200 k=0.050): not a rung of a one-dimensional ladder
