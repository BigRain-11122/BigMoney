# One file that is not an instrument

r2329 counted days on which a non-live stem in `data/daily` could be ranked next to the live ETF it copies. This page prices that seat: the same engine and score on the panel as shipped and on the panel with every non-live key dropped, plus what the book actually held.

<!-- BEGIN GENERATED (scripts/etf_book_universe_leg_impact.py run) -->
Book cutoff **2026-12-09**, r20 / n5, 8.00 bp per side. The two panels hold the same price files; B drops 0 key(s) whose stem is not a live six-digit code (none). 1657 keys as shipped -> 1657 live keys.

| arm | cagr | vol | sharpe | maxdd | worst year | turnover |
|---|---|---|---|---|---|---|
| A_as_shipped | 8.88% | 10.25% | 0.915 | -12.54% | -0.94% | 1.255 |
| B_live_only | 8.88% | 10.25% | 0.915 | -12.54% | -0.94% | 1.255 |

Gap (as shipped minus live-only): **+0.00 pp** CAGR, **+0.00 pp** drawdown, turnover +0.000. The materiality line was fixed before the run at 0.2 pp.

### what the extra seat actually did

| | as shipped | live only |
|---|---|---|
| decisions | 84 | 84 |
| decisions holding a non-live key | 0 | 0 |
| of those, held next to its own live twin (2/5 of the book on one ETF) | 0 | 0 |
| of those, held without its twin | 0 | 0 |
| first / last double-held bar | None / None | None / None |
| decision bars whose composition differs between the arms | 0 (0 name-slot(s)) | |
| decision bars that differ only in name ORDER (same five names) | 0 | |


### does the gap live in both halves

| half | as shipped cagr | live only cagr | gap |
|---|---|---|---|
| IS | 4.79% | 4.79% | +0.00 pp |
| OOS | 14.76% | 14.76% | +0.00 pp |

### the book at its last rebalance

Last rebalance **2026-11-11** on a panel whose tail bar is 2026-12-09. Live-only book: `511160`, `511580`, `159650`, `159651`, `511360`.

No held name is priced on a stale bar at this rebalance.

### how the second arm was allowed to reuse the first arm's features

Features are computed once on the superset panel and reindexed. `column_independence_proof()` recomputed 6 ranked factor(s) on a random 40-column sub-panel: max absolute difference **0** (bit-identical).

### verdict

`FAKE_NEVER_SEATED` -- no rebalance in this arm's window ever picked a non-live key; the defect is structural (it can be ranked) rather than realised
<!-- END GENERATED -->
