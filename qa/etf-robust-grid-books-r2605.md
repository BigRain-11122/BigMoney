# QA — ETF robustness grid: eighteen cells, how many books? (r2605)

**Face:** `scripts/etf_robust_grid_books.py` → `results/etf_robust_grid_books.json` + `research/ETF-ROBUST-GRID-BOOKS.md`
**Question.** `results/etf_robust_pf.json` prints 18 cells (3 holdings × 3 rebalance × 2 cost) and all of them are positive. Is that 18 pieces of evidence, or fewer?
**Verdict.** `EIGHTEEN_CELLS_NINE_BOOKS` — the 18 cells are **9 books printed twice**, and those 9 books carry an effective independent count of **n_eff = 1.284** (mean pairwise daily-return correlation 0.751).

## Gates run this round

| gate | command | result |
|---|---|---|
| offline fixtures | `python scripts/etf_robust_grid_books.py selftest` | **20/20 PASS** |
| rebuild (live panel) | `python scripts/etf_robust_grid_books.py run` | rc0, 9 books / 18 cells / 0 identity pairs / n_eff 1.284 |
| re-derive from the stored face | `python scripts/etf_robust_grid_books.py check` | **CHECK OK** (9 books / 18 cells / 0 identity pairs / n_eff 1.284) + `STALE_PANEL` disclosure (see below) |

## The three claims and how each is made falsifiable

1. **The 5bp cell is the 10bp cell's book.** Test is a ratio test on `net / gross`: a constant
   drag must be a step function that only falls, and only on fill bars. Measured on all nine
   books: **every ratio is monotone**, and the number of falling steps (154/81/41/164/83/41/167/83/41
   at 5bp; identical at 10bp) sits under `ceil(bars / rebalance) + 2` in every case. A cost knob
   that changed the holdings would move the ratio on a non-fill bar and be caught by the
   monotone/move-count assertion (`selftest` L1/L2/L8 pin both directions).
2. **No two (holdings, rebalance) pairs are the same book.** Gross daily returns compared on all
   36 pairs; the minimum max-absolute-deviation is above `1e-12`, so `identity_pairs = []`. If
   two pairs had held the same names on every bar, they would collapse and `check` would re-derive
   the collapsed group list (`selftest` L3 pins the tolerance both ways).
3. **The nine books are highly co-moving.** Mean off-diagonal correlation **0.751**, min pair
   **0.570** (N3_R10 vs N8_R40), max **0.963** (N5_R10 vs N8_R10). Kish effective count
   `n / (1 + (n-1)ρ) = 9 / 7.012 = 1.284` — re-derived in `check` from the stored matrix
   (`selftest` L4 pins ρ=1→1, ρ=0→n, ρ=0.5→n/2.5).

## Cost arithmetic verified without the published face

Every fill's turnover is recovered from the ratio drops (`turn_i = -Δratio / (cost × ratio_prev)`)
and its mean is compared to the engine's own `mean(turns)` with a 10% band, for both cost levels
and all nine books. This is what lets the face stand even though the published grid was built on
an earlier panel.

## STALE_PANEL disclosure (not a defect)

`worst |mine − published| = 0.0600` on `cagr`/`sharpe`/`maxdd`. `results/etf_robust_pf.json`
carries **no cutoff stamp**, so it cannot be proven to be the same panel; this face re-ran on the
live panel (`evidence_cutoff = 2026-12-07`, 1,677 bars). Per the r1934 rule (own cutoff moved →
say STALE, not CHECK FAILED), `check` prints `STALE_PANEL` and does **not** treat the difference as
a reproduction failure. The face records `published_stale: true` and `worst_vs_published: 0.06`.

## Not verified (honest)

1. `n_eff` is computed on **daily** returns. Two books can co-move at 0.95 daily and still end at
   different 6-year CAGRs (they do: 5.73% to 8.77%). `n_eff` answers "how much independent daily
   information", not "how many independent outcomes".
2. Kish's formula assumes a single common correlation; the real matrix ranges 0.570–0.963, so
   1.284 is a summary, not a count of clusters.
3. The face re-ran the engine twice per book (cost 0 and cost 10bp) plus once at 5bp for the step
   test; the 5bp and 10bp **published** cells beyond the 10bp comparison are not individually
   re-verified against the old face (the old face has no cutoff, so that comparison could not be
   made identical anyway).
4. `SAME_BOOK_TOL = 1e-12` on stored returns (rounded to 8 decimals) is stricter than the storage
   resolution — the identity test is therefore run on the rounded series inside `check` and on the
   full-precision series inside `build`; no pair was anywhere near the line (min deviation ≫ tol),
   so the asymmetry did not decide anything.
5. The panel's own survivorship/repair gaps (r2571/r2575 family) apply unchanged; this face does
   not repair them and does not claim to.
