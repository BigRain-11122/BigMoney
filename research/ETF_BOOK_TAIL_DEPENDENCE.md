# Does the book earn it on many days, or on a handful?

Generated 2026-12-01 00:07:53 · evidence cutoff 2026-11-30 · 1673 bars · payload `results/etf_book_tail_dependence.json`

## Verdict

**ROBUST_TO_TAILS** — the 10 best bars are only 6% of the up-move and the book keeps 58% of its cagr without its 10 best bars

## Baseline (the number every other face quotes)

| cagr | sharpe | maxdd | vol | years |
| --- | --- | --- | --- | --- |
| 9.17% | 0.961 | -12.59% | 10.04% | 6.91 |

Top 10 bars carry **6.2%** of the gross up-move.

## Drop-best arms vs random-drop placebo

| bars removed | cagr | sharpe | cagr delta | placebo pct | placebo p05 | placebo p50 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 8.60% | 0.915 | -0.57 pp | 0.0% | 9.42% | 9.56% |
| 5 | 6.95% | 0.770 | -2.22 pp | 0.0% | 9.17% | 9.53% |
| 10 | 5.30% | 0.614 | -3.87 pp | 0.0% | 9.01% | 9.50% |

Best month (2025-08) removed: cagr 8.13% (-1.04 pp).

## The book next door does not match bar for bar

`NAV-2026-11-30.json` publishes the same production book (1672 bars to 2026-11-30). Over 1672 overlapping bars the daily returns differ by up to **0.0431**, so these are not the same path: that face quotes **9.48%** cagr / 0.979 sharpe / -11.32% maxdd and this one quotes **9.17%** / 0.961 / -12.59% (**-0.31 pp**).

Both numbers are honest about their own path; the divergence is a second implementation of the same book, not a tail effect. Until it is resolved, quote neither as *the* production number without naming the face it came from.

Best month (2025-08) removed: cagr 8.13% (-1.04 pp).

## How to read this

- The drop-best arms are arithmetic on the book's own published bars, not a re-simulation.
- The placebo says what dropping *any* k bars usually costs, so the drop-best reading is
  compared against luck rather than against zero.
- A verdict of TAIL_DEPENDENT does not say the book is wrong; it says the headline CAGR is
  a statement about a few days, and no sizing rule can reproduce it ex ante.
