# ETF book atlas -- the toll ladder

**NOT QUOTABLE: the 12-cell ordering clears its own phase noise only below 2.23bp/side, and the buffer knob never clears it on a dose -- both knobs are zero-cost objects.**

## Toll ladder (buffer k=0)

| toll bp | spread pp | band pp | clears | argmax | cadence eff | width eff |
|---|---|---|---|---|---|---|
| 0 | 7.38 | 6.82 | yes | n5/R10 | +6.08 | +0.60 |
| 5 | 6.14 | 6.83 | no | n8/R10 | +4.80 | +0.36 |
| 10 | 4.82 | 6.79 | no | n8/R10 | +3.72 | +0.44 |
| 20 | 3.57 | 6.94 | no | n8/R10 | +2.64 | -0.72 |
| 40 | 3.49 | 6.33 | no | n5/R20 | -1.59 | +0.52 |

verdict: **ORDERING_IS_A_TOLL_ARTEFACT**

- spread falls from 7.38pp at 0bp to 3.49pp at 40bp (rank corr -1.000)
- median cell band stays 6.82 -> 6.33pp across the same rungs (band is not the mover)
- the two series cross at 2.23bp/side
- at the production toll (8bp) interpolated spread 5.34pp vs band 6.81pp
- the FAST cadence is worth +6.08pp at 0bp and -1.59pp at 40bp -- the ranking of the cadence knob inverts at 40bp/side
- the width knob moves the other way: +0.60 -> +0.52pp (rank corr -0.300), i.e. wider is worth more as the toll rises
- the ordering is monotone in the toll and gone by the production toll: no width/cadence sentence from this grid is quotable at 8bp/side

## Buffer ladder (production toll 10bp/side)

| buffer k | spread pp | band pp | clears |
|---|---|---|---|
| 0.00 | 4.82 | 6.79 | no |
| 0.02 | 5.53 | 7.45 | no |
| 0.05 | 4.95 | 6.69 | no |
| 0.10 | 5.49 | 6.56 | no |
| 0.20 | 5.14 | 6.46 | no |
| 0.30 | 6.25 | 5.89 | yes |
| 0.40 | 5.75 | 6.03 | no |

verdict: **SINGLE_RUNG_CROSSING_IS_ONE_DRAW**

- 1 of 7 buffer strengths clear the band (one draw in 7 if the label were coin-flip)
- spread drifts up with k (rank corr 0.714) but only 1 rung ever clears the band, so the correlation is carried by rungs that never clear it
- band is flat (5.89 .. 7.45pp), so the label moves on spread alone
- a strength ladder whose only crossing is non-monotone is the r1325 single-arm reading again: the ladder, not the arm, is the ruler

## Excluded (moves two knobs at once)
- etf_book_phase_atlas_buffer_k05_cost05.json -- moves two knobs at once (cost=0.00050 k=0.050): not a rung of a one-dimensional ladder
- etf_book_phase_atlas_buffer_k05_cost20.json -- moves two knobs at once (cost=0.00200 k=0.050): not a rung of a one-dimensional ladder
