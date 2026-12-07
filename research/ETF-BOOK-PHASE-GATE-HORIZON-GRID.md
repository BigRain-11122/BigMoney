# There is no book-level top-2 share: the same four years read 0.82 or 0.70 depending on how many years you also count

Face: `scripts/etf_book_phase_gate_horizon_grid.py`
Receipt: `results/etf_book_phase_gate_horizon_grid.json`
Cutoff: 2026-12-04 · universe 1545 · bars 5295 · capacity 36.72M CNY (1-day, 5% ADV) · 270 cells

## The question this answers

r2577 swept the decision start and found every ADMIT of the three nobond books in the first
half-year of the panel (8/42, 2/42, 5/42 starts, none after 2020-07), and read that as
"the ADMIT is where the sample starts". But a start sweep moves two things at once:

* **which calendar years** are inside the sample (a 2020-01 entry sees 2020..2026),
* **how long the sample is** (6.9 years from 2020-01, 4.0 from 2022-11).

This face puts every cell on a complete calendar-year boundary — a cell ends at 1 January
of `entry.year + h`, so the only partial year is the first one — and reads the frozen gate
on both axes:

* **composition axis**: every entry read at `h = 4` (uniform length; the blocks are
  2020-2023, 2021-2024, 2022-2025 — different years, same length),
* **length axis**: the producer's `PHASE_STARTS` entries read at `h = 4, 5, 6` (same
  entry, whole years added one at a time).

Truncating a *level* curve at 1 January is safe by construction: `Y.yearly_returns` reads
each year as last/first inside that year, so a complete year's return is bit-identical
however far the cell is cut (selftest L8). Adding a year to a cell adds exactly one year
and changes nothing else.

## Rule (frozen before the read, in the receipt)

`ADMIT` = `candidate_year_gate.admission_block` on that cell's own yearly returns. Then:

| condition | state |
|---|---|
| no ADMIT at h=4 and none on the length entries | `ADMIT_NOWHERE_IN_GRID` |
| nothing at h=4, something at h≥5 | `ADMIT_NEEDS_LENGTH_NOT_YEARS` |
| every h=4 ADMIT in the earliest entry year | `ADMIT_TRACKS_THE_YEARS` |
| h=4 ADMITs in two or more entry years | `ADMIT_SURVIVES_THE_YEARS` |

Printed beside the state, never folded in: `admit_rate_h4`, `admits_by_entry_year_h4`,
`bind_counts_h4`, per-cell `failing_checks`, and the gate's own full-years-only verdict
(the partial first year is disclosed, never switched — r1934).

## Reading

| book | state | h=4 admits | by entry year | binding checks (h=4 cells, n=42) |
|---|---|---|---|---|
| `nobond_vt08_adopted` | `ADMIT_TRACKS_THE_YEARS` | 8/42 | 2020: 8, 2021: 0, 2022: 0 | Y4_top2_share ×34 |
| `nobond_base` | `ADMIT_TRACKS_THE_YEARS` | 2/42 | 2020: 2, 2021: 0, 2022: 0 | Y4_top2_share ×40 · Y3_worst_year ×1 |
| `nobond_vt08_floor_050` | `ADMIT_TRACKS_THE_YEARS` | 5/42 | 2020: 5, 2021: 0, 2022: 0 | Y4_top2_share ×37 |

So on the composition axis r2577 survives: at a **fixed four-year length**, later blocks
never admit (2021-2024 top-2 median 0.7304/0.7480/0.7379, 2022-2025 median
0.8401/0.8654/0.8429 — the 0.70 line is above nothing). And at `h = 5` the same holds
(2020 entries 9-10/18 admit, 2021 entries 0/12).

Then the length axis says something r2577 could not say, and it is the part that matters.

### One entry, one book, three windows

`nobond_base`, entry 2020-01-01, the 2020-2023 yearly returns are the same in all three
cells (+25.99, +9.52, +2.33, +5.27):

| cell | years measured | top-2 share | 70% line | verdict |
|---|---|---|---|---|
| h=4 | 2020-2023 | 0.8237 | fail | CONDITIONAL |
| h=5 | 2020-2024 (+13.34) | **0.6967** | pass | **ADMIT** |
| h=6 | 2020-2025 (+53.73) | 0.7236 | fail | CONDITIONAL |

`nobond_vt08_adopted`: 0.6374 ADMIT → 0.5883 ADMIT → 0.7169 CONDITIONAL.
`nobond_vt08_floor_050`: 0.6967 ADMIT → 0.6288 ADMIT → 0.6721 ADMIT.

Across the whole grid the verdict moves with nothing but the horizon on
**2/30 · 7/30 · 5/30** entries (h4→h5) and **8/18 · 8/18 · 4/18** (h5→h6), and the admits
per horizon are `8/42, 10/30, 2/18` (adopted), `2/42, 9/30, 1/18` (base),
`5/42, 10/30, 8/18` (floor_050).

### Why: the ruler is a ratio over the year set, not a property of the book

`G.year_metrics` computes `top2_share = (two largest yearly returns) / (sum of all yearly
returns)`. Both terms are functions of *the set of years in the sample*:

* the **floor is 2/n** — 0.50 at four years, 0.40 at five, 0.333 at six — so a book with
  perfectly even years is judged "concentrated" at n=4 and "fine" at n=6;
* adding one big year moves the numerator (+53.73 enters the top two in the 2020-2025
  cell) while the denominator grows a little more.

That is the same object r2552 measured in the volatility channel and r2571 in the premium
channel: a reading whose scale is set by the window, not by the thing being measured. The
2025 return of +43% to +54% (sum-of-years basis, all three arms) is what turns every window
that contains it into a refusal; the 2020-2023 block is the only one where the arms are
moderate enough to sometimes clear a line drawn at 0.70 over four terms.

Two ruler defects are printed, not fixed here (fixing them is a gate change = adoption
round, not a read):

1. with a negative year inside, `top2_share` can exceed 1.0 — 6 of 270 cells do (e.g.
   `adopted` 2020-01-15 h=4: 1.501 on a 16.29 total), because the denominator is a signed
   sum;
2. the line 0.70 is 40% above the four-year floor (0.50) and 2.1× the six-year floor
   (0.333), so "the same concentration" is a different pass rate at every n.

## What this changes

* **No adoption decision may quote top-2 share without its n and its year set.** The number
  is not a property of the book; the same book and the same four years read 0.8237 or
  0.6967.
* r2577's "ADMIT is start luck" is correct only at fixed length, and its open-ended reading
  (2020-01 → 2026-12) was itself a horizon artefact: it excluded the 2026 partial year and
  included 2025, which is the composition that fails.
* The books' 2020-2023 window (0.64-0.70 for two arms) is the only stretch where this ruler
  can be cleared; the honest description is *"a book that clears a 0.70 four-year top-2 line
  when you start at the panel's first bar and stop before 2024"*, which is not a book
  property.

## Not done (honest)

* No new gate, no adoption, no change to any published verdict — this face only measures.
  A replacement concentration ruler (one with no n term: e.g. per-year excess over the
  book's own median, or a fixed-window top-2 computed on a rolling basis) needs its own
  prereg and is the natural next product.
* Nothing wired to the S6 chain or the smoke suite: this round was `CONTENTION rc=3`
  (2 hosts alive, 20 peer-only shared faces at round start), so only new-file faces landed.
* Cells overlap heavily in calendar years; the shares are shares over entries, not
  probabilities, and carry no p-value.

## Verify

```
python scripts/etf_book_phase_gate_horizon_grid.py selftest   # 14/14
python scripts/etf_book_phase_gate_horizon_grid.py run        # 42 entries x 3 arms, 122.7s
python scripts/etf_book_phase_gate_horizon_grid.py check      # CHECK OK books=3 entries=42
```

`check` re-derives every one of the 270 cell verdicts from the cell's own stored yearly
returns through the frozen gate (no engine), re-derives each book's state from its cells,
and rejects any cell whose boundary is not 1 January or whose entry has no h=4 row.
