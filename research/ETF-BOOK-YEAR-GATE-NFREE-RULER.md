# Three ways to take the length out of the year gate, and none of them is enough

r2578 showed the frozen year gate's `Y4_top2_share` check answers a question about the
window; r2579 answered the policy half of it (single cell vs h=4 majority vs all cells)
and left one pointer: *replace the line with something that does not carry `n`*. This
round runs that pointer on the same 270 cells and reports where it lands.

- face: `scripts/etf_book_year_gate_nfree_ruler.py`
- receipt: `results/etf_book_year_gate_nfree_ruler.json`
- input: `results/etf_book_phase_gate_horizon_grid.json` — 42 entries × h∈{4,5,6} × 3 books,
  asof 2026-12-07T15:58:02+08:00, evidence cutoff 2026-12-04
- engine/gate: `candidate_year_gate` imported; `TOP2_SHARE_MAX=0.70`, `POSITIVE_YEARS_SHARE=0.70`,
  `WORST_YEAR_FLOOR_PP=-15.0`, `CAPACITY_FLOOR_CNY=20M` never retuned here

## Four arms, all fixed before the read

| arm | what moves | statistic scored against `0.70` |
|---|---|---|
| `A_raw` | nothing (the incumbent) | `top2_share = (two best years) / (all years)` |
| `B_nfree` | **the line**, converted into n-free units | `f = (top2 − 2/n) / (1 − 2/n)`, line `0.40` |
| `C_noconvert` | negative control: same `f`, line left at `0.70` | `f` |
| `D_top_half` | **the count**, so "the best half" means the same fraction at any `n` | `sum(best ceil(n/2) years) / sum(all years)`, line `0.70` |

`F_LINE = (0.70 − 2/4)/(1 − 2/4) = 0.40` is not a hand number: it is the incumbent line
read at the length the gate is normally quoted at (h=4), so **at h=4 arms A, B and D are
bit-identical** and `self_checks` asserts it cell by cell. `D`'s equal-share baseline is
`0.5` at every `n`, which is why its line needs no conversion at all.

`C` is the control that proves the conversion is load bearing: if leaving the line at
`0.70` in f-units did not read systematically **looser**, the conversion would be a label.

## What the 270 cells say

| book | flips A / B / C / D | ADMITs A / B / C / D |
|---|---|---|
| `nobond_vt08_adopted` | 8 / 8 / 10 / 8 | 20 / 15 / 70 / 8 |
| `nobond_base` | 9 / 2 / 9 / 2 | 12 / 3 / 57 / 2 |
| `nobond_vt08_floor_050` | 7 / 6 / 9 / 5 | 23 / 11 / 71 / 5 |
| **all three** | **24 / 16 / 28 / 15** | **55 / 29 / 198 / 15** |

A *flip* is one entry (same start date) whose verdicts across the length grid are not all
the same **and** include at least one `ADMIT` — i.e. the verdict was decided by how many
years were counted, not by the book. `C` reads 198 ADMITs out of 270 against A's 55, so the
conversion direction is right and the control fires.

Verdict: `TOP_HALF_RULER_CUTS_BUT_KEEPS_FLIP` (15 < 24, 37.5% of the flips removed, none
book reaches zero), cross-length verdict `NO_RULER_IS_LENGTH_INVARIANT`.

## Splitting the flips by which lengths are compared

| book | subset | A / B / C / D |
|---|---|---|
| `nobond_vt08_adopted` | h∈{4,5,6} | 8 / 8 / 10 / 8 |
| | h∈{4,5} (one step) | 2 / 1 / 8 / 8 |
| | h∈{4,6} (two steps) | 6 / 8 / 4 / 8 |
| `nobond_base` | h∈{4,5,6} | 9 / 2 / 9 / 2 |
| | h∈{4,5} | 7 / 1 / 9 / 2 |
| | h∈{4,6} | 3 / 2 / 3 / 2 |
| `nobond_vt08_floor_050` | h∈{4,5,6} | 7 / 6 / 9 / 5 |
| | h∈{4,5} | 5 / 1 / 7 / 5 |
| | h∈{4,6} | 5 / 5 / 4 / 5 |
| all | h∈{4,5} | 14 / 3 / 24 / 15 |
| all | h∈{4,6} | 14 / 15 / 11 / 15 |

Two things fall out that the aggregate hid:

1. **Converting the line helps only for adjacent lengths.** On `h∈{4,5}` arm B takes 14
   flips down to 3; on `h∈{4,6}` it takes 14 up to 15. The floor term `2/n` is a smooth
   function of `n`, so removing it fixes the step 4→5 and does nothing for the jump 4→6,
   where the change is dominated by the data, not by the line.
2. **`D` is worse than A on adjacent lengths** (15 vs 14) because `ceil(n/2)` jumps from
   2 to 3 when the sample goes from four years to five: the fraction goes 0.50 → 0.60, a
   one-year jump in the count, and the third-best year is not a small addition.

## Why no statistic can carry this

The top-2 share has **two** `n` terms, and the arms only address the first:

- the **floor** `2/n` — removed by `B`;
- the **sample shape** — appending a real year changes what the two best years are. The
  frozen block from r2578 is the honest example: 2020-01-01 at h=4 is `ADMIT`, and at h=5
  the same entry simply *has* 2024 (`+13.34%`) in its sample. The verdict moved because
  the book grew, not because the ruler moved.

`D` fixes the fraction but only asymptotically (`k/n = 0.5 + 1/(2n)` on odd `n`), and the
one-step subset shows that the residual is not a rounding detail — it is a whole year.

The selftest states the distinction directly (legs 16–18): duplicate every year of a
4-year sample — the shape is unchanged by construction, so a length-invariant statistic
must not move. `D` holds to 1e-12; `A` moves (`0.833 → 0.667`); `B` moves too
(`0.667 → 0.556`). That is the precise property each arm buys, and it is not the property
the gate needs: the gate is not asked about duplicated samples, it is asked about one
sample that keeps growing.

## What this closes and what it does not

- **Closes** r2579's pointer (a): there is no conversion of the top-2 statistic that makes
  the yearly gate length-invariant on this grid. Further tuning of the statistic is not a
  research direction; it is a named dead end.
- **Confirms** r2579's policy answer by elimination: since the statistic cannot be fixed,
  the window must be fixed. `S2_GRID_H4_MAJORITY` is the only arm in the earlier face
  whose cells all share one length, and it reads REFUSE for all three books.
- **If a cross-length quote is unavoidable**, quote adjacent lengths with the converted
  line and say so; do not quote a jump (4→6) as if the line had been repaired.

## Not done (honest)

- No engine run: this face reads the r2578 receipt and re-derives every cell from its own
  yearly block; no new backtest, no new data.
- No significance claim: the flips are a count over 42 overlapping entries, not a
  probability (r2578's disclosure carried forward).
- Not wired to the S6 chain or the smoke suite yet (this round is `CONTENTION`-free but the
  face landed after the chain slice started).
- `D`'s negative-year overshoot (`top-half > 1`, 6/270 cells) is printed, not smoothed.
