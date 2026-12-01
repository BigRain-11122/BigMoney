# ETF book atlas -- the toll ladder

**NOT QUOTABLE at the production toll: the ordering dies at 2.25bp/side.**

## Toll ladder (buffer k=0)

| toll bp | spread pp | band pp | clears | argmax | cadence eff | width eff |
|---|---|---|---|---|---|---|
| 0 | 7.38 | 6.82 | yes | n5/R10 | +6.08 | +0.60 |
| 5 | 6.03 | 6.72 | no | n8/R10 | +4.59 | +0.68 |
| 10 | 4.86 | 6.76 | no | n8/R10 | +3.76 | +0.47 |
| 20 | 4.22 | 7.15 | no | n3/R10 | +2.50 | -0.69 |
| 40 | 3.49 | 6.33 | no | n5/R20 | -1.59 | +0.52 |

verdict: **ORDERING_IS_A_TOLL_ARTEFACT**

- spread falls from 7.38pp at 0bp to 3.49pp at 40bp (rank corr -1.000)
- median cell band stays 6.82 -> 6.33pp across the same rungs (band is not the mover)
- the two series cross at 2.25bp/side
- at the production toll (8bp) interpolated spread 5.33pp vs band 6.74pp
- the FAST cadence is worth +6.08pp at 0bp and -1.59pp at 40bp -- the ranking of the cadence knob inverts at 40bp/side
- the width knob moves the other way: +0.60 -> +0.52pp (rank corr -0.600), i.e. wider is worth more as the toll rises
- the ordering is monotone in the toll and gone by the production toll: no width/cadence sentence from this grid is quotable at 8bp/side

## Buffer ladder (production toll 10bp/side)

| buffer k | spread pp | band pp | clears |
|---|---|---|---|
| 0.00 | 4.86 | 6.76 | no |
| 0.02 | 5.07 | 6.70 | no |
| 0.05 | 4.75 | 6.57 | no |
| 0.10 | 5.58 | 6.52 | no |
| 0.20 | 5.42 | 6.18 | no |
| 0.30 | 6.25 | 5.89 | yes |
| 0.40 | 6.89 | 6.11 | yes |

verdict: **BUFFER_WIDENS_THE_ORDERING**

- 2 of 7 buffer strengths clear the band (one draw in 7 if the label were coin-flip)
- spread has no dose: 4.86 / 5.07 / 4.75 / 5.58 / 5.42 / 6.25 / 6.89 across k=0.00 / 0.02 / 0.05 / 0.10 / 0.20 / 0.30 / 0.40 (rank corr 0.857)
- band is flat (5.89 .. 6.76pp), so the label moves on spread alone

## Excluded (moves two knobs at once)
- etf_book_phase_atlas_buffer_k05_cost05.json -- moves two knobs at once (cost=0.00050 k=0.050): not a rung of a one-dimensional ladder
- etf_book_phase_atlas_buffer_k05_cost20.json -- moves two knobs at once (cost=0.00200 k=0.050): not a rung of a one-dimensional ladder
