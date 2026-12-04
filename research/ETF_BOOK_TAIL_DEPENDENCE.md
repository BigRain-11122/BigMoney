# Does the book earn it on many days, or on a handful?

Generated 2026-12-04 18:34:32 · evidence cutoff 2026-12-04 · 1677 bars · payload `results/etf_book_tail_dependence.json`

## Verdict

**ROBUST_TO_TAILS** — the 10 best bars are only 6% of the up-move and the book keeps 57% of its cagr without its 10 best bars

## Baseline (the number every other face quotes)

| cagr | sharpe | maxdd | vol | years |
| --- | --- | --- | --- | --- |
| 9.08% | 0.952 | -12.59% | 10.03% | 6.92 |

Top 10 bars carry **6.2%** of the gross up-move.

## Drop-best arms vs random-drop placebo

| bars removed | cagr | sharpe | cagr delta | placebo pct | placebo p05 | placebo p50 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 8.51% | 0.905 | -0.57 pp | 0.0% | 9.30% | 9.45% |
| 5 | 6.86% | 0.760 | -2.22 pp | 0.0% | 9.08% | 9.42% |
| 10 | 5.22% | 0.605 | -3.86 pp | 0.0% | 8.87% | 9.39% |

Best month (2025-08) removed: cagr 8.02% (-1.06 pp).

## The book next door does not match bar for bar

`NAV-2026-12-04.json` publishes the same production book (1676 bars to 2026-12-04). Over 1676 overlapping bars the daily returns differ by up to **0.0431**, so these are not the same path: that face quotes **9.63%** cagr / 0.994 sharpe / -11.32% maxdd and this one quotes **9.08%** / 0.952 / -12.59% (**-0.55 pp**).

Both numbers are honest about their own path; the divergence is a second implementation of the same book, not a tail effect. Until it is resolved, quote neither as *the* production number without naming the face it came from.

Best month (2025-08) removed: cagr 8.02% (-1.06 pp).

## How to read this

- The drop-best arms are arithmetic on the book's own published bars, not a re-simulation.
- The placebo says what dropping *any* k bars usually costs, so the drop-best reading is
  compared against luck rather than against zero.
- A verdict of TAIL_DEPENDENT does not say the book is wrong; it says the headline CAGR is
  a statement about a few days, and no sizing rule can reproduce it ex ante.
