# The sleeve's premium reading: how much of it is which bonds we hold?

generated 2026-12-03T07:45:27+08:00 · evidence cutoff 2026-12-02 · bar 2026-12-02

**THE_SWAP_ALONE_CAN_CHANGE_THE_BUCKET**


| what | value |
|---|---|
| swaps seen / priced on both sides | 179 / 132 |
| median turnover per swap | 30.0% |
| membership step: median |churn| | 2.18 pp |
| membership step: p90 |churn| | 5.55 pp |
| membership step: largest |churn| | 12.06 pp |
| ordinary day (not a swap): median |change| | 0.84 pp |
| ordinary day: p90 |change| | 2.80 pp |
| churn median ÷ ordinary-day median | 2.61 |
| biggest swap ÷ ordinary-day p90 | 4.31 |

## Does a swap alone move a label?

- month ends examined: **82**; within 10 bars of a swap: **53**; bucket changed by the swap alone: **17**.
- the edges are the *actual* series' own tertiles, held fixed for both readings, so a change here is the reading moving, not the ruler drifting.


## Today

| what | value |
|---|---|
| reading (2026-12-02) | 10.837% |
| cheap below / rich above | 10.274% / 18.046% |
| distance to nearest edge | 0.56 pp |
| swap step p90 | 5.55 pp |
| reading sits inside the swap step | yes |
| label in force (parent face, read 2026-11-30) | mid |

## Reconciliation with the parent face

`book_pair_sleeve_premium.sleeve_premium` — 4413 days compared, max |diff| **0.0** (tolerance 1e-09).


## The swaps that moved it most

| date | turnover | before | after | churn (pp) |
|---|---|---|---|---|
| 2018-09-11 | 70% | 17.28 | 5.23 | -12.06 |
| 2026-07-17 | 25% | 22.52 | 11.22 | -11.30 |
| 2025-02-24 | 30% | 14.73 | 5.96 | -8.78 |
| 2025-04-22 | 20% | 19.60 | 11.25 | -8.36 |
| 2025-10-21 | 35% | 8.39 | 0.13 | -8.25 |
| 2024-05-27 | 35% | 12.00 | 4.50 | -7.50 |
| 2021-12-01 | 25% | 12.04 | 18.68 | 6.64 |
| 2023-06-28 | 30% | 12.68 | 6.23 | -6.45 |

## What this face does not claim

- membership is rebuilt from the parent's pick formula because neither parent publishes its holdings; the 1e-9 reconciliation only proves the two implementations agree, not that either equals the traded book
- the counterfactual reading drops bonds that delisted since the swap, so a swap that saved a defaulted name flatters the pre-swap side in those months
- a tertile label is a coarse ruler: a reading that moves 3pp inside the mid bucket is invisible to this face even though it is the same 3pp the desk sees
- churn_pp is a median-of-medians: two sets of 20 with the same median can differ in every bond, so this is a lower bound on membership noise
