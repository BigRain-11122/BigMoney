# Is the 60-day vol window load-bearing, or a champion on one calendar?

Face: `results/etf_book_vol_window_phase.json` (evidence cutoff 2026-12-04, 1677 bars, 4 phases, 94.6 s).

## Verdict

**ADOPT_WINDOW** -- best alternative 30d, earned the +0.02 Sharpe bar in 4/4 phases, no worse out of sample in 4/4.

Published window: 60 days (stays).

## Does the difference survive a paired ruler?

The older face on this axis (`results/etf_book_voltarget_phase.json`) calls the same shorter-window win *within noise*, because it compares a +1.50pp paired gain to the control's own 1.81pp CAGR spread across phases -- a between-phase spread applied to a paired effect. Here the two books' own return difference inside each phase is bootstrapped (circular blocks of one rebalance cycle, 1,000 draws, seeded by draw index):

| phase | paired mean | 5%-95% band | share > 0 |
|---|---|---|---|
| 0 | +0.95 pp/yr | [-0.05, +2.03] | 94.1% |
| 1 | +1.85 pp/yr | [+0.78, +3.11] | 100.0% |
| 2 | +1.22 pp/yr | [+0.18, +2.43] | 97.2% |
| 3 | +0.47 pp/yr | [-0.29, +1.24] | 84.9% |

Paired read: **MIXED_ACROSS_PHASES** (arm 30d vs control 60d).

Shipped window stays: yes -- the frozen Sharpe bar says adopt, but the paired band still contains zero in 2 of 4 phases (MIXED_ACROSS_PHASES) -- a production change needs the paired ruler to clear too, so the shipped window stays and the whole ladder is published.

Older face on the same axis (read, not re-derived): window 20d vs 60d control, median **+1.50pp**, median Sharpe +0.12, share up 1.00, its own noise floor **1.81pp** -> `within noise`.

## Sharpe by window and phase (full window)

| phase | start | 30d | 45d | 60d | 90d | 120d |
|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 1.074 | 1.061 | 0.994 | 0.859 | 0.837 |
| 1 | 2020-01-09 | 1.040 | 0.932 | 0.891 | 0.840 | 0.826 |
| 2 | 2020-01-16 | 0.951 | 0.902 | 0.841 | 0.729 | 0.707 |
| 3 | 2020-01-23 | 1.164 | 1.073 | 1.107 | 1.003 | 0.981 |

## Out of sample (bars after 2023-12-31)

| phase | 30d | 45d | 60d | 90d | 120d |
|---|---|---|---|---|---|
| 0 | 1.766 | 1.722 | 1.662 | 1.443 | 1.414 |
| 1 | 1.526 | 1.353 | 1.348 | 1.354 | 1.261 |
| 2 | 1.522 | 1.445 | 1.356 | 1.264 | 1.227 |
| 3 | 1.374 | 1.219 | 1.344 | 1.203 | 1.201 |

## Per-window read

| window | phases earned | phases OOS not worse | Sharpe delta range |
|---|---|---|---|
| 30d | 4/4 | 4/4 | +0.057 .. +0.149 |
| 45d | 3/4 | 3/4 | -0.034 .. +0.067 |
| 90d | 0/4 | 0/4 | -0.135 .. -0.051 |
| 120d | 0/4 | 0/4 | -0.157 .. -0.065 |

## What the winning window actually changes (shipped vs best)

| phase | shipped 60d scale / vol / Sharpe | best 30d scale / vol / Sharpe |
|---|---|---|
| 0 | 0.712 / 10.2% / 0.994 | 0.726 / 10.3% / 1.074 |
| 1 | 0.713 / 10.7% / 0.891 | 0.729 / 10.9% / 1.040 |
| 2 | 0.725 / 10.6% / 0.841 | 0.740 / 10.7% / 0.951 |
| 3 | 0.738 / 9.8% / 1.107 | 0.740 / 9.8% / 1.164 |

A shorter estimate reacts faster, so it also holds MORE of the book: the mean scale rises in every phase, and the delivered vol drifts above the 8% label. The Sharpe column is the part that is not just extra exposure.

## Rule (frozen before the first run)

ADOPT_WINDOW iff some window earns >= sharpe_gain over the shipped window on the full calendar AND is no worse out of sample in >= share_min of the phases; PHASE_DEPENDENT iff the best window earns the bar on at least one phase but fewer than share_min (the answer is a property of where the cycle starts); WINDOW_INERT iff no window earns the bar on any phase and every window sits within sharpe_gain of the shipped one everywhere (the axis carries no result, the shipped value is safe); REJECT_WINDOW_CHANGE otherwise (no window earns the bar, but some is further than sharpe_gain away on at least one phase)

Identity: the 60d arm reproduces the published production card in the phase that prices the shipped span = **PASS**.

Rows: `results/etf_book_vol_window_phase.json::phase_rows`.
