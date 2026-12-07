# QA — r2580 year-gate n-free ruler

Charter checks for `scripts/etf_book_year_gate_nfree_ruler.py`
(`research/ETF-BOOK-YEAR-GATE-NFREE-RULER.md`).

| # | check | result |
|---|---|---|
| 1 | producer untouched | `scripts/candidate_year_gate.py` imported only; `git status` shows no edit to it or to the r2578 grid receipt |
| 2 | no published verdict rewritten | `results/supply_candidates.json`, `results/etf_book_admission_gap.json`, `results/etf_book_year_gate_length_policy.json` not written this round |
| 3 | every cell re-derived, not trusted | `self_checks` re-derives `top2_share` from each cell's own yearly block (stored vs re-derived ≤ 5e-4) and re-runs the frozen gate: `A_raw` == stored verdict on 270/270; `check` re-runs all 270 again from the grid |
| 4 | rule fixed before the read | F_LINE (0.40), the four arms, the flip definition, the subset list and the verdict words are all printed in `rule` inside the receipt |
| 5 | the arms are identical where they must be | `self_checks` asserts A == B == D at h=4 for every cell (n=4 ⇒ best half is top-2 and f maps onto the line exactly) |
| 6 | only Y4 is allowed to move | `self_checks` asserts no arm's failing-check set differs from A's outside `Y4_top2_share` |
| 7 | negative control present and firing | `C_noconvert` (line unconverted) must read ≥ A's ADMITs for every book; it reads 198 vs 55, 70 vs 20, 57 vs 12, 71 vs 23 |
| 8 | length invariance stated as a property, not a hope | selftest legs 16–18: duplicating a 4-year sample leaves D unchanged (1e-12) while A moves 0.833→0.667 and B moves 0.667→0.556 |
| 9 | no silent rounding / no None-as-pass | `n<4` yields `f=None` (never a pass); a negative-total sample yields no share; both asserted |
| 10 | a single-length subset cannot claim a fix | `self_checks` asserts `h4` subset flip count is 0 for every book — it is trivially 0 and the card says so |
| 11 | read-only over shared faces | writes only `results/etf_book_year_gate_nfree_ruler.json` |
| 12 | determinism | `run` is a pure function of the input receipt (no clock in the body, no network, no engine) |
| 13 | honest limits stated | card "Not done": no engine run, no p-value, not wired to chain/smoke yet |

Commands run:

```
python scripts/etf_book_year_gate_nfree_ruler.py selftest   -> selftest 20/20 (rc0)
python scripts/etf_book_year_gate_nfree_ruler.py run        -> 3 books / 270 cells (rc0)
python scripts/etf_book_year_gate_nfree_ruler.py check      -> CHECK OK books=3 cells=270 (rc0)
```

Not claimed: nothing about adoption, capacity, or whether the year gate should be
replaced — this face only establishes that no converter of the top-2 statistic is
length-invariant on this grid.
