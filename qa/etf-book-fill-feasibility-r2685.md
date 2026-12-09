# QA — ETF book fill feasibility (r2685 bm-c)

Face: `results/etf_book_fill_feasibility.json`
Script: `scripts/etf_book_fill_feasibility.py`
Card: `research/ETF_BOOK_FILL_FEASIBILITY.md`
Cutoff: 2026-12-09

| # | check | evidence | result |
|---|---|---|---|
| 1 | selftest | `python scripts/etf_book_fill_feasibility.py --selftest` | 9/9 PASS |
| 2 | live run | `... run` rc0, 35.25s | PASS |
| 3 | recomputation | `... check` → `CHECK OK (buys=639 sells=627 sealed=0)` | PASS |
| 4 | verdict determinism | check compares counts, verdict and cutoff against the published face | PASS |
| 5 | engine untouched | no edit to `scripts/etf_composite_pf.py` / `etf_equity_alpha.py`; score and panel imported | PASS |
| 6 | pool fidelity | bond-free filter imported from `etf_equity_alpha.classify` (1,548 names) | PASS |
| 7 | grid fidelity | declared grid R20 / 12 names / start 2020-01-02 / fill at next bar's open | PASS |
| 8 | frozen rule | 10% tier 0.097, 20% tier 0.197, material line 2% (sibling's line), words in the face | PASS |
| 9 | no shared-face writes | new script + new face + card + QA only (CONTENTION round) | PASS |
| 10 | honest limits | volume leg not loaded; 1 missing print disclosed; probe-first design disclosed | PASS |

Reading (for the round report): 1,266 fills since 2020, 0 sealed at either tier, 1 missing
open print (0.079%), worst buy gap +2.96%, worst sell gap -2.76% → the declared fill exists.
