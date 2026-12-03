# Does the book earn it on many days, or on a handful?

Generated 2026-12-02 20:44:52 · evidence cutoff 2026-12-02 · 1675 bars · payload `results/etf_book_tail_dependence.json`

## Verdict

**ROBUST_TO_TAILS** — the 10 best bars are only 6% of the up-move and the book keeps 58% of its cagr without its 10 best bars

## Baseline (the number every other face quotes)

| cagr | sharpe | maxdd | vol | years |
| --- | --- | --- | --- | --- |
| 9.19% | 0.962 | -12.59% | 10.03% | 6.92 |

Top 10 bars carry **6.2%** of the gross up-move.

## Drop-best arms vs random-drop placebo

| bars removed | cagr | sharpe | cagr delta | placebo pct | placebo p05 | placebo p50 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 8.61% | 0.916 | -0.58 pp | 0.0% | 9.41% | 9.57% |
| 5 | 6.96% | 0.771 | -2.23 pp | 0.0% | 9.20% | 9.54% |
| 10 | 5.32% | 0.615 | -3.87 pp | 0.0% | 9.00% | 9.51% |

Best month (2025-08) removed: cagr 8.14% (-1.05 pp).

## The book next door does not match bar for bar

`NAV-2026-12-02.json` publishes the same production book (1674 bars to 2026-12-02). Over 1674 overlapping bars the daily returns differ by up to **0.0431**, so these are not the same path: that face quotes **9.60%** cagr / 0.990 sharpe / -11.32% maxdd and this one quotes **9.19%** / 0.962 / -12.59% (**-0.41 pp**).

Both numbers are honest about their own path; the divergence is a second implementation of the same book, not a tail effect. Until it is resolved, quote neither as *the* production number without naming the face it came from.

Best month (2025-08) removed: cagr 8.14% (-1.05 pp).

## How to read this

- The drop-best arms are arithmetic on the book's own published bars, not a re-simulation.
- The placebo says what dropping *any* k bars usually costs, so the drop-best reading is
  compared against luck rather than against zero.
- A verdict of TAIL_DEPENDENT does not say the book is wrong; it says the headline CAGR is
  a statement about a few days, and no sizing rule can reproduce it ex ante.
