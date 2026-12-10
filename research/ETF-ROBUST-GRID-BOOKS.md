# ETF robustness grid: eighteen cells, how many books?

**Question.** `results/etf_robust_pf.json` prints 18 cells (3 holdings x 3 rebalance x 2 cost) and every one of them is positive. Is that 18 pieces of evidence?

**Answer.** EIGHTEEN_CELLS_NINE_BOOKS -- the cost knob is a constant drag, not a second experiment. The 18 cells are **9 books** printed twice, and those 9 books move together at an average correlation of **0.751**, which leaves an effective independent count of **1.284**.

## 1. Is the 5bp cell the same book as the 10bp cell?

Test: `net / gross` must be a step function that only falls, and only on fill bars. A move on any other bar would mean the cost knob changed the holdings.

| book | bars | fills (<= expected) | 5bp steps | 10bp steps | only falls | cost moved book |
|---|---|---|---|---|---|---|
| N3_R10 | 1679 | 170 | 154 | 154 | yes | no |
| N3_R20 | 1679 | 86 | 81 | 81 | yes | no |
| N3_R40 | 1679 | 44 | 41 | 41 | yes | no |
| N5_R10 | 1679 | 170 | 164 | 164 | yes | no |
| N5_R20 | 1679 | 86 | 83 | 83 | yes | no |
| N5_R40 | 1679 | 44 | 41 | 41 | yes | no |
| N8_R10 | 1679 | 170 | 167 | 167 | yes | no |
| N8_R20 | 1679 | 86 | 83 | 83 | yes | no |
| N8_R40 | 1679 | 44 | 41 | 41 | yes | no |

## 2. Are any two (holdings, rebalance) pairs the same book?

No two pairs are the same book: every (holdings, rebalance) pair holds a different set of names on at least one bar.

## 3. How independent are the books?

| book | gross CAGR | gross Sharpe | gross maxDD | 10bp CAGR | 10bp Sharpe | 10bp maxDD | vs published |
|---|---|---|---|---|---|---|---|
| N3_R10 | +8.51% | 0.879 | -13.14% | +5.83% | 0.628 | -13.84% | 1e-03 |
| N3_R20 | +8.69% | 0.892 | -15.80% | +7.13% | 0.746 | -15.91% | 7e-03 |
| N3_R40 | +9.33% | 0.905 | -10.02% | +8.54% | 0.837 | -10.02% | 6e-02 |
| N5_R10 | +10.15% | 0.954 | -12.67% | +7.39% | 0.721 | -13.28% | 2e-02 |
| N5_R20 | +10.20% | 1.036 | -12.54% | +8.55% | 0.885 | -12.54% | 4e-02 |
| N5_R40 | +8.62% | 0.866 | -12.54% | +7.79% | 0.792 | -12.54% | 2e-03 |
| N8_R10 | +11.51% | 1.098 | -11.31% | +8.78% | 0.864 | -12.36% | 3e-03 |
| N8_R20 | +9.44% | 0.920 | -12.47% | +7.81% | 0.778 | -12.47% | 4e-03 |
| N8_R40 | +6.54% | 0.652 | -12.47% | +5.75% | 0.583 | -12.47% | 4e-03 |

Mean pairwise correlation **0.751**, effective independent count **1.284** out of 9 books.

**Panel note.** The published grid was built on an earlier panel; this face re-ran on the live one (cutoff **2026-12-09**), so worst |mine - published| = **0.0620**. The cost arithmetic does not depend on that comparison -- every fill's turnover is recovered from the ratio drops and matches the engine's own mean turnover.

## 4. What `n_eff` says, and what it does not

`n_eff` measures something narrow and useful: how many **independent daily return streams** the nine books amount to. At 1.284 it says the nine settings mostly hold the same names on the same days -- a reader who adds them up is adding the same information nine times.

It does **not** say the parameter choice is irrelevant. Across the nine books the 10bp CAGR runs **+5.75% to +8.78%** (spread 3.03 pp, std 1.05 pp) and Sharpe **0.583 to 0.885** -- so picking a corner instead of the middle costs a few points a year. The honest reading is: **one selection logic, nine settings, ~1.3 streams of daily evidence, and a 3-4pp/yr spread that is luck of the corner rather than nine discoveries.**

## What this changes

- "All 18 cells are positive" is a **robustness** statement about one book across nine parameter pairs, not 18 independent confirmations. Any future count of evidence should use the book count, not the cell count.
- The cost axis is still worth printing (it prices the turnover), but a reader who counts cells will double-count every book.
- A high mean correlation does not make the grid useless: it means the nine pairs are nine *settings of one idea*, and the honest evidence is the single idea's out-of-sample behaviour, not the nine settings' agreement.

## Reproduction

```
python scripts/etf_robust_grid_books.py run       # rebuild this face (panel ~50s)
python scripts/etf_robust_grid_books.py check     # re-derive stats/corr/verdict
python scripts/etf_robust_grid_books.py selftest  # offline fixtures
```
