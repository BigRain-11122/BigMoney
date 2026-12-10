# Is the 60-day vol window load-bearing, or a champion on one calendar?

Face: `results/etf_book_vol_window_phase.json` (evidence cutoff 2026-12-09, 1680 bars, 4 phases, 67.3 s).

## Verdict

**ADOPT_WINDOW** -- best alternative 30d, earned the +0.02 Sharpe bar in 4/4 phases, no worse out of sample in 4/4.

Published window: 60 days (stays).

## Does the difference survive a paired ruler?

The older face on this axis (`results/etf_book_voltarget_phase.json`) calls the same shorter-window win *within noise*, because it compares a +1.50pp paired gain to the control's own 1.81pp CAGR spread across phases -- a between-phase spread applied to a paired effect. Here the two books' own return difference inside each phase is bootstrapped (circular blocks of one rebalance cycle, 1,000 draws, seeded by draw index):

| phase | paired mean | 5%-95% band | share > 0 |
|---|---|---|---|
| 0 | +0.94 pp/yr | [-0.05, +2.00] | 93.7% |
| 1 | +1.83 pp/yr | [+0.78, +3.04] | 100.0% |
| 2 | +1.21 pp/yr | [+0.12, +2.43] | 97.4% |
| 3 | +0.47 pp/yr | [-0.27, +1.24] | 85.4% |

Paired read: **MIXED_ACROSS_PHASES** (arm 30d vs control 60d).

Shipped window stays: yes -- the frozen Sharpe bar says adopt, but the paired band still contains zero in 2 of 4 phases (MIXED_ACROSS_PHASES) -- a production change needs the paired ruler to clear too, so the shipped window stays and the whole ladder is published.

Older face on the same axis (read, not re-derived): window 20d vs 60d control, median **+1.50pp**, median Sharpe +0.12, share up 1.00, its own noise floor **1.81pp** -> `within noise`.

## Sharpe by window and phase (full window)

| phase | start | 30d | 45d | 60d | 90d | 120d |
|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 1.073 | 1.059 | 0.992 | 0.858 | 0.836 |
| 1 | 2020-01-09 | 1.061 | 0.954 | 0.913 | 0.862 | 0.848 |
| 2 | 2020-01-16 | 0.960 | 0.911 | 0.851 | 0.739 | 0.716 |
| 3 | 2020-01-23 | 1.165 | 1.074 | 1.108 | 1.004 | 0.982 |

## Out of sample (bars after 2023-12-31)

| phase | 30d | 45d | 60d | 90d | 120d |
|---|---|---|---|---|---|
| 0 | 1.761 | 1.716 | 1.656 | 1.437 | 1.408 |
| 1 | 1.569 | 1.400 | 1.396 | 1.402 | 1.309 |
| 2 | 1.540 | 1.465 | 1.376 | 1.284 | 1.245 |
| 3 | 1.374 | 1.220 | 1.344 | 1.204 | 1.202 |

## Per-window read

| window | phases earned | phases OOS not worse | Sharpe delta range |
|---|---|---|---|
| 30d | 4/4 | 4/4 | +0.057 .. +0.148 |
| 45d | 3/4 | 3/4 | -0.034 .. +0.067 |
| 90d | 0/4 | 0/4 | -0.134 .. -0.051 |
| 120d | 0/4 | 0/4 | -0.156 .. -0.065 |

## What the winning window actually changes (shipped vs best)

| phase | shipped 60d scale / vol / Sharpe | best 30d scale / vol / Sharpe |
|---|---|---|
| 0 | 0.712 / 10.2% / 0.992 | 0.726 / 10.3% / 1.073 |
| 1 | 0.713 / 10.7% / 0.913 | 0.729 / 10.9% / 1.061 |
| 2 | 0.725 / 10.6% / 0.851 | 0.740 / 10.7% / 0.960 |
| 3 | 0.738 / 9.8% / 1.108 | 0.740 / 9.8% / 1.165 |

A shorter estimate reacts faster, so it also holds MORE of the book: the mean scale rises in every phase, and the delivered vol drifts above the 8% label. The Sharpe column is the part that is not just extra exposure.

## Rule (frozen before the first run)

ADOPT_WINDOW iff some window earns >= sharpe_gain over the shipped window on the full calendar AND is no worse out of sample in >= share_min of the phases; PHASE_DEPENDENT iff the best window earns the bar on at least one phase but fewer than share_min (the answer is a property of where the cycle starts); WINDOW_INERT iff no window earns the bar on any phase and every window sits within sharpe_gain of the shipped one everywhere (the axis carries no result, the shipped value is safe); REJECT_WINDOW_CHANGE otherwise (no window earns the bar, but some is further than sharpe_gain away on at least one phase)

Identity: the 60d arm reproduces the published production card in the phase that prices the shipped span = **PASS**.

Rows: `results/etf_book_vol_window_phase.json::phase_rows`.
