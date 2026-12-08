# CB gate -- does the kill window ever hold the book?

Face: `scripts/cb_gate_floor_occupancy.py` | result: `results/cb_gate_floor_occupancy.json` | cutoff **2026-12-07** | generated 2026-12-08T10:29:15

## The question, and why the previous answer was not yet actionable

`cb_gate_floor_funding` printed a window: floors between **20.99pp** and **22.32pp** kill the empty band and no band, so inside those 1.32pp the band looks worth its premium. A window is a place, not a number. This face asks the two things a rule needs: how much time the book spends inside the window, and how much of that width one close can jump.

## Verdict

**LINE_IS_DECIDED_BY_ONE_BAR**

* empty band (the adopted rule, band = 0pp) reaches the window in **72 bars** over **110 calendar days** in **9 episode(s)**, longest **40 bars / 64 days**
* the largest one-bar deepening taken below the window's floor is **2.89pp** = **218%** of the window's width; **3** bar(s) jump at least half the window
* deepest hole **22.32pp** on 2018-10-18; the book sits at **11.33pp** at the cutoff; **0** bar(s) sit below the window (past the kill side)

Read: the floor's position *inside* the window is not a decision this book lets you make -- a single close can carry the account from above the window to below it. A kill floor therefore has to be set with a buffer (or on a slower statistic), not at an integer inside a band one bar wide.

## Occupancy per cell

| refill_q | band pp | maxdd pp | bars in window | days | episodes | longest bars | one-bar jump pp | verdict |
|---|---|---|---|---|---|---|---|---|
| 0.80 | 0 | 22.32 | 72 | 110 | 9 | 40 | 2.89 | LINE_IS_DECIDED_BY_ONE_BAR |
| 0.75 | 5 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |
| 0.70 | 10 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |
| 0.65 | 15 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |
| 0.60 | 20 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |
| 0.55 | 25 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |
| 0.50 | 30 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |
| 0.45 | 35 | 20.99 | 1 | 1 | 1 | 1 | 0.45 | WINDOW_IS_A_KNIFE_EDGE |

## The price of the window, read at bars instead of years

r2596 priced the band as "+3.2 years of life at a 20% floor". A kill rule fires on closes, so the same fact belongs in bars: how many bars each band buys before the window's top floor is first breached.

| refill_q | band pp | first breach bar at 22.32pp | bars gained vs empty |
|---|---|---|---|
| 0.80 | 0 | 2742 | 0 |
| 0.75 | 5 | never | n/a |
| 0.70 | 10 | never | n/a |
| 0.65 | 15 | never | n/a |
| 0.60 | 20 | never | n/a |
| 0.55 | 25 | never | n/a |
| 0.50 | 30 | never | n/a |
| 0.45 | 35 | never | n/a |

Read: the band does not *delay* the breach, it *removes* it (every band cell is "never" at the window's top floor). So the window is not a postponement you can budget for -- it is one bit, kill or no kill, decided on the bar that crosses it.

## Occupancy ladder (empty band)

The window's own 72 bars, read through the same 1pp buckets (3 in 20-21pp + 58 in 21-22pp + 11 in 22-23pp) -- the lower edge 20.99pp falls inside a bucket, which is why the histogram below does not show them as one block.

| depth bucket pp | bars | deepest pp |
|---|---|---|
| 0-1 | 418 | 1.00 |
| 1-2 | 343 | 1.99 |
| 2-3 | 310 | 2.99 |
| 3-4 | 208 | 4.00 |
| 4-5 | 371 | 5.00 |
| 5-6 | 386 | 6.00 |
| 6-7 | 459 | 7.00 |
| 7-8 | 373 | 8.00 |
| 8-9 | 159 | 9.00 |
| 9-10 | 79 | 9.98 |
| 10-11 | 69 | 10.99 |
| 11-12 | 30 | 11.91 |
| 12-13 | 16 | 12.99 |
| 13-14 | 12 | 13.92 |
| 14-15 | 48 | 15.00 |
| 15-16 | 132 | 16.00 |
| 16-17 | 505 | 17.00 |
| 17-18 | 44 | 17.99 |
| 18-19 | 28 | 18.99 |
| 19-20 | 30 | 19.99 |
| 20-21 | 54 | 21.00 |
| 21-22 | 58 | 21.98 |
| 22-23 | 11 | 22.32 |
| 23-24 | 0 | 0.00 |
| 24-25 | 0 | 0.00 |
| 25-26 | 0 | 0.00 |
| 26-27 | 0 | 0.00 |
| 27-28 | 0 | 0.00 |
| 28-29 | 0 | 0.00 |
| 29-30 | 0 | 0.00 |

## Provenance

* panel: 814125 rows, 1066 codes, 2007-07-12 -> 2026-12-07
* the window is re-derived here from the same cells; cross-face agreement with the published funding face: **True**
* frozen before the run: ladder bucket 1.0pp, knife = episodes under 10 bars, one-bar jump counts at 50% of the window
* occupancy only: nothing selected, no ledger row, no SEED.
