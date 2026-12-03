# QA — ETF book month concentration (r2449, bm-c)

**Face:** `results/etf_book_month_concentration.json`
**Script:** `scripts/etf_book_month_concentration.py`

## Charter checks

| check | result |
|---|---|
| script runs end-to-end on the live panel | PASS (rc0, face written, 6.91y / 1,650 bars) |
| self-test covers both directions of the verdict | PASS 9/9 (spread book → SPREAD; collapse → A_FEW_MONTHS; short window → UNMEASURABLE) |
| identity: month bucketing reproduces the engine path | PASS (gap 7.5e-15 ≤ 1e-9) |
| gate re-derives the verdict from published rows | PASS (`--check` rc0 → CHECK OK) |
| frozen criteria echoed and compared | PASS (top_k/spread_line/positive_month_line/min_whole_months all equal) |
| partial edge months excluded from statistics | PASS (first/last keys listed as partial, not counted) |
| no engine / exit_rules touched | PASS (read-only import of the shipped engine) |
| no future data | PASS (engine call unchanged; only arithmetic over its own path) |
| fails closed on missing face | PASS (`--check` on absent face returns STALE rc3) |

## Numbers cross-check

- months: 82 whole, positive share 0.597561 (= 49/82)
- top-3 share of positive sum 0.21211; best months 2025-08 / 2022-11 / 2020-07
- leave-out: CAGR 0.0973 → 0.0619 (kept 0.636177), Sharpe 1.002 → 0.692, maxDD −0.1132 → −0.1177
- rolling 12m: 82 windows, 8.5% negative, worst −6.6%, median +7.9%

## Not claimed

- not a sample-out result (all 2020+; the pre-2020 face is the one that says no)
- does not price execution basis (owned by `execution_basis`)
- not wired into the S6 chain yet — the chain was in flight this round; adding a LEG mid-run
  would shift leg indices of the resident progress (r2422/r2437 class), so wiring is deferred
  to the next round after the chain settles.
