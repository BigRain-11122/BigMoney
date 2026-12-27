# Does the book earn it on many days, or on a handful?

Generated 2026-12-27 12:09:45 · evidence cutoff 2026-12-25 · 1692 bars · payload `results/etf_book_tail_dependence.json`

## Verdict

**ROBUST_TO_TAILS** — the 10 best bars are only 6% of the up-move and the book keeps 58% of its cagr without its 10 best bars

## Baseline (the number every other face quotes)

| cagr | sharpe | maxdd | vol | years |
| --- | --- | --- | --- | --- |
| 9.13% | 0.959 | -12.59% | 10.00% | 6.98 |

Top 10 bars carry **6.2%** of the gross up-move.

## Drop-best arms vs random-drop placebo

| bars removed | cagr | sharpe | cagr delta | placebo pct | placebo p05 | placebo p50 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 8.57% | 0.913 | -0.56 pp | 0.0% | 9.35% | 9.50% |
| 5 | 6.93% | 0.769 | -2.20 pp | 0.0% | 9.10% | 9.45% |
| 10 | 5.30% | 0.614 | -3.83 pp | 0.0% | 8.95% | 9.44% |

Best month (2025-08) removed: cagr 8.09% (-1.04 pp).

## The book next door does not match bar for bar

`NAV-2026-12-25.json` publishes the same production book (1691 bars to 2026-12-25). Over 1691 overlapping bars the daily returns differ by up to **0.0431**, so these are not the same path: that face quotes **9.54%** cagr / 0.986 sharpe / -11.32% maxdd and this one quotes **9.13%** / 0.959 / -12.59% (**-0.41 pp**).

Both numbers are honest about their own path; the divergence is a second implementation of the same book, not a tail effect. Until it is resolved, quote neither as *the* production number without naming the face it came from.

Best month (2025-08) removed: cagr 8.09% (-1.04 pp).

## How to read this

- The drop-best arms are arithmetic on the book's own published bars, not a re-simulation.
- The placebo says what dropping *any* k bars usually costs, so the drop-best reading is
  compared against luck rather than against zero.
- A verdict of TAIL_DEPENDENT does not say the book is wrong; it says the headline CAGR is
  a statement about a few days, and no sizing rule can reproduce it ex ante.
