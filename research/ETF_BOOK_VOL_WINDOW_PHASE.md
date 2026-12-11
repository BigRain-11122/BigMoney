# Is the 60-day vol window load-bearing, or a champion on one calendar?

Face: `results/etf_book_vol_window_phase.json` (evidence cutoff 2026-12-10, 1681 bars, 4 phases, 79.5 s).

## Verdict

**ADOPT_WINDOW** -- best alternative 30d, earned the +0.02 Sharpe bar in 4/4 phases, no worse out of sample in 4/4.

Published window: 60 days (stays).

## Does the difference survive a paired ruler?

The older face on this axis (`results/etf_book_voltarget_phase.json`) calls the same shorter-window win *within noise*, because it compares a +1.50pp paired gain to the control's own 1.81pp CAGR spread across phases -- a between-phase spread applied to a paired effect. Here the two books' own return difference inside each phase is bootstrapped (circular blocks of one rebalance cycle, 1,000 draws, seeded by draw index):

| phase | paired mean | 5%-95% band | share > 0 |
|---|---|---|---|
| 0 | +0.94 pp/yr | [-0.11, +2.04] | 93.8% |
| 1 | +1.84 pp/yr | [+0.78, +2.99] | 100.0% |
| 2 | +1.22 pp/yr | [+0.12, +2.45] | 96.6% |
| 3 | +0.47 pp/yr | [-0.29, +1.23] | 85.0% |

Paired read: **MIXED_ACROSS_PHASES** (arm 30d vs control 60d).

Shipped window stays: yes -- the frozen Sharpe bar says adopt, but the paired band still contains zero in 2 of 4 phases (MIXED_ACROSS_PHASES) -- a production change needs the paired ruler to clear too, so the shipped window stays and the whole ladder is published.

Older face on the same axis (read, not re-derived): window 20d vs 60d control, median **+1.50pp**, median Sharpe +0.12, share up 1.00, its own noise floor **1.81pp** -> `within noise`.

## Sharpe by window and phase (full window)

| phase | start | 30d | 45d | 60d | 90d | 120d |
|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 1.068 | 1.055 | 0.987 | 0.853 | 0.831 |
| 1 | 2020-01-09 | 1.054 | 0.947 | 0.905 | 0.855 | 0.841 |
| 2 | 2020-01-16 | 0.953 | 0.905 | 0.844 | 0.732 | 0.710 |
| 3 | 2020-01-23 | 1.162 | 1.070 | 1.104 | 0.999 | 0.978 |

## Out of sample (bars after 2023-12-31)

| phase | 30d | 45d | 60d | 90d | 120d |
|---|---|---|---|---|---|
| 0 | 1.749 | 1.705 | 1.644 | 1.424 | 1.397 |
| 1 | 1.554 | 1.383 | 1.378 | 1.385 | 1.294 |
| 2 | 1.526 | 1.450 | 1.361 | 1.269 | 1.231 |
| 3 | 1.367 | 1.212 | 1.335 | 1.194 | 1.193 |

## Per-window read

| window | phases earned | phases OOS not worse | Sharpe delta range |
|---|---|---|---|
| 30d | 4/4 | 4/4 | +0.058 .. +0.149 |
| 45d | 3/4 | 3/4 | -0.034 .. +0.068 |
| 90d | 0/4 | 0/4 | -0.134 .. -0.050 |
| 120d | 0/4 | 0/4 | -0.156 .. -0.064 |

## What the winning window actually changes (shipped vs best)

| phase | shipped 60d scale / vol / Sharpe | best 30d scale / vol / Sharpe |
|---|---|---|
| 0 | 0.714 / 10.2% / 0.987 | 0.728 / 10.3% / 1.068 |
| 1 | 0.713 / 10.7% / 0.905 | 0.729 / 10.9% / 1.054 |
| 2 | 0.725 / 10.6% / 0.844 | 0.740 / 10.7% / 0.953 |
| 3 | 0.738 / 9.8% / 1.104 | 0.740 / 9.8% / 1.162 |

A shorter estimate reacts faster, so it also holds MORE of the book: the mean scale rises in every phase, and the delivered vol drifts above the 8% label. The Sharpe column is the part that is not just extra exposure.

## Rule (frozen before the first run)

ADOPT_WINDOW iff some window earns >= sharpe_gain over the shipped window on the full calendar AND is no worse out of sample in >= share_min of the phases; PHASE_DEPENDENT iff the best window earns the bar on at least one phase but fewer than share_min (the answer is a property of where the cycle starts); WINDOW_INERT iff no window earns the bar on any phase and every window sits within sharpe_gain of the shipped one everywhere (the axis carries no result, the shipped value is safe); REJECT_WINDOW_CHANGE otherwise (no window earns the bar, but some is further than sharpe_gain away on at least one phase)

Identity: the 60d arm reproduces the published production card in the phase that prices the shipped span = **PASS**.

Rows: `results/etf_book_vol_window_phase.json::phase_rows`.
