# QA — rebal=10 capacity at capital (r2727)

**Face** `rebal10_capacity_at_capital` · **cutoff** 2026-12-10 · **verdict**
`CAPACITY_KILLS_THE_LEVER`

| # | Check | Evidence | State |
|---|---|---|---|
| 1 | The engine reproduces the published control arm | `verify`: rebal=20 @ 10.00 bp = **11.4264%** vs r2726's 11.43 (tol 0.05 pp) | PASS |
| 2 | The lever reproduces the published flat reading | `lever_flat`: rebal=10 @ 5.29 bp = **13.9016%** vs r2726's `at_measured_cost` 13.90 (tol 0.05 pp) | PASS |
| 3 | Both arms share one engine, window and cost model | same `etf_robust_pf.open_to_open_equity`, same panel, same `vol_target=0.08` | PASS |
| 4 | The participation gate is enforced in the reading | 20M: p95 **12.79%**, max **21.27%**; 50M: p95 **31.98%**, max **53.17%** — H3 (≤5%) fails at both | FAIL (by construction, that is the finding) |
| 5 | The 3-day fill window is respected | 20M: p95 **3** days, max **5**; 50M: p95 **7**, max **11** — H4 fails at both | FAIL (same) |
| 6 | Clipping removes notional and invents none | `clipped_cny` = 3.09M (20M) / 12.19M (50M), both positive; selftest L22/L23 | PASS |
| 7 | The capacity ceiling is re-derived in closed form | **14.1M CNY** = min over legs of `3 x 5% x ADV / dw_share` | PASS |
| 8 | The face is priced on the bar the panel ends on | `check` rc0, cutoff 2026-12-10 | PASS |
| 9 | The selftest cannot be passed by a losing arm | L18–L21: a 4% arm fails H1 and H2, one tick over the cap fails H3, 4 days fails H4 | PASS |
| 10 | Two runs are byte-identical | `selftest 23/23`, `run` rc0, `check` rc0 | PASS |

**Readings**

| capital | per-name CAGR | clipped CAGR | equivalent cost | vs control |
|---|---|---|---|---|
| control (4.59 bp) | — | — | 4.59 bp | — |
| 20M | 9.03% | 9.12% | **24.46 bp** | **−3.19 pp** |
| 50M | 6.29% | 7.15% | **35.60 bp** | **−5.93 pp** |

**What the face decides.** r2726 closed the cost question: rebal 20 → 10 pays 5.29 bp
and its gate flips at 16.33 bp, so the +1.26 pp is real *on a flat per-side charge*.
This face adds the one thing that charge assumes away — **size**. At 5% of ADV20 per
single order and a 3-day fill, the 5-name book can only carry **14.1M CNY** before the
first name needs a fourth day. At 20M the participation tax alone (10 bp × √(p/1%),
p95 = 12.8%) pushes the equivalent cost to 24.46 bp, and the lever loses 3.19 pp to the
control. At 50M it loses 5.93 pp.

**Self-caught this round (1).** The first `check` asserted "clipping cannot add money"
by comparing compounded levels. That is wrong in a falling market: a clipped book holds
*less*, so it loses less and can print a **higher** CAGR on a perfectly correct run
(9.12% > 9.03%). The assertion now tests the traded notional (`clipped_cny >= 0`), which
is the quantity that actually cannot be negative.

**Not verified (honest).**
1. K = 10 bp at 1% ADV is a convention borrowed from `etf_book_capacity`, not
   re-calibrated on this book — the capacity tax is only as good as that constant.
2. ADV20 is the panel's own amount column, one bar behind the fill.
3. The clipped curve assumes the finished part fills at the 5% cap for exactly
   `max_days` days; price drift while working the order is not modelled.
4. S6 chain leg and smoke leg are **not** wired this round (CONTENTION rc3 — a peer host
   is driving the shared faces); the face is a standalone producer until a clean window.
5. Exploratory: no preregistration row, no ledger booking.
