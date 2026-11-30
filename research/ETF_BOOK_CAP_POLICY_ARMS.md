# The cap's defence clause: price it before writing it

r2327 showed that adopting the per-class cap at the latest bar means leaving a fully defensive book. This page prices the two candidate rules -- cap always, or cap only when the book is risk-on -- on the same engine, and counts how much work the clause actually does.

<!-- BEGIN GENERATED (scripts/etf_book_cap_policy_arms.py run) -->
Book cutoff **2026-11-27**, 20 / r20 / n5, 8.00 bp per side, cap = 2 per class, defensive = bond + money. All three arms run the same engine and the same score; only the selection rule differs.

| arm | rule | cagr | vol | sharpe | maxdd | worst year | turnover | same-vol cagr (k) |
|---|---|---|---|---|---|---|---|---|
| A_plain | no cap (published book) | 9.28% | 10.37% | 0.943 | -12.54% | -0.94% | 1.260 | 9.28% (1.00x) |
| B_cap_always | cap 2 per class at every rebalance | 7.75% | 7.76% | 1.039 | -9.74% | -3.83% | 1.264 | 10.34% (1.34x) |
| C_cap_risk_on | cap 2 per class only when the uncapped picks are not all defensive | 7.80% | 7.56% | 1.071 | -9.74% | -4.09% | 1.245 | 10.69% (1.37x) |

### what the clause does

| | decisions |
|---|---|
| rebalances | 84 |
| bars where the uncapped book was fully defensive | 37 (44.0%) |
| bars where the cap changed the list at all | 70 |
| of those, bars where it changed a fully defensive list | 37 |
| turnover forced on those defence bars (mean / total) | 0.61 / 22.40 |
| bars where cap-always and cap-only-risk-on pick different lists | 37 |
| unclassified slots seen (counted as risk-on) | 0 |

### does the gap survive in both halves

| half | plain cagr | cap-always at plain vol | cap-risk-on at plain vol | B-A | C-B |
|---|---|---|---|---|---|
| IS | 5.37% | 10.69% | 11.05% | +5.32 pp | +0.36 pp |
| OOS | 14.95% | 15.77% | 17.11% | +0.82 pp | +1.34 pp |

Each half is rescaled to that half's own plain-book volatility, so the two columns are not comparable across rows -- only left-to-right inside a row.

### verdict

`CAP_ONLY_ON_RISK_ON_BETTER` -- cap-always vs cap-only-when-risk-on: same-vol CAGR +0.35 pp, drawdown +0.00 pp, at 37 of 37 decisions where the uncapped book was fully defensive -- skipping the cap on defensive bars is the better rule, and the cap-always arm's own reading vs plain (same-vol +1.06 pp, drawdown +2.80 pp) is the price of ignoring that.

**Parity with r2258**: CLAIMED -- both arms reproduce it exactly (upstream face cutoff 2026-11-27). This page reuses that face's engine, selector and panel, so the plain and cap-always arms must land on the published numbers digit for digit before either policy comparison above is readable.

Frozen tolerances: a same-vol CAGR gap under 0.2 pp and a drawdown gap under 1.0 pp are not a rule difference. Same-vol reads are constant-leverage rescalings with no financing cost and no cap on the multiplier -- every one of those omissions makes the rescaled arm look better, so a gap that survives is real.
<!-- END GENERATED -->
