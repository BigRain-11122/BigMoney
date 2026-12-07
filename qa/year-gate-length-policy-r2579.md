# QA — r2579 year-gate length policy

Charter checks for `scripts/etf_book_year_gate_length_policy.py`
(`research/ETF-BOOK-YEAR-GATE-LENGTH-POLICY.md`).

| # | check | result |
|---|---|---|
| 1 | producer untouched | `scripts/candidate_year_gate.py` imported only; `git status` shows no edit to it |
| 2 | no published verdict rewritten | `results/supply_candidates.json`, `results/etf_book_admission_gap.json` not written this round |
| 3 | every cell verdict re-derived, not trusted | `check` re-runs the frozen gate on all 270 cells from their own stored yearly returns; 0 disagreements |
| 4 | rule fixed before the read | policies, the "strictly more than half" line and the admit word are printed in `rule` inside the receipt; the line was written before the admit counts were read |
| 5 | negative controls present | selftest L1 an evenly positive book must ADMIT; L2 a one-dominant-year book must read CONDITIONAL; L2b CONDITIONAL never counts as an admit; L5 an empty book is NOT_EVALUABLE not a pass |
| 6 | no silent rounding of the gate's own words | L4/L4c: single-cell ADMIT and single-cell CONDITIONAL get separate state names |
| 7 | line sensitivity disclosed | `line_headroom.max_admit_share_all = 0.2556` printed, so the reader can see the 50% line sits far above the data |
| 8 | read-only over shared faces | writes only `results/etf_book_year_gate_length_policy.json` |
| 9 | determinism | `run` is a pure function of the input receipt (no clock, no network, no engine) |
| 10 | honest limits stated | research card "Not done" section: no p-value, one receipt, grid starts 2020, not wired to chain/smoke |

Commands run:

```
python scripts/etf_book_year_gate_length_policy.py selftest   -> SELFTEST 9/9 PASS (rc0)
python scripts/etf_book_year_gate_length_policy.py run        -> 3 books / 270 cells (rc0)
python scripts/etf_book_year_gate_length_policy.py check      -> CHECK OK books=3 cells=270 (rc0)
```

Not claimed: nothing about adoption, capacity, or whether the year gate should be replaced.
