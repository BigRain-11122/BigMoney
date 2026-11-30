# One file that is not an instrument

r2329 counted days on which a non-live stem in `data/daily` could be ranked next to the live ETF it copies. This page prices that seat: the same engine and score on the panel as shipped and on the panel with every non-live key dropped, plus what the book actually held.

<!-- BEGIN GENERATED (scripts/etf_book_universe_leg_impact.py run) -->
Book cutoff **2026-11-27**, r20 / n5, 8.00 bp per side. The two panels hold the same price files; B drops 1 key(s) whose stem is not a live six-digit code (`510880_t73`). 1648 keys as shipped -> 1647 live keys.

The dropped file(s) cleared both gates (>= 120 bars, >= 20M 20d amount) on `510880_t73`: 2860 bar(s); the census below is how many of those the book actually spent a slot on. Rankable and held are different quantities (r2329's upper bound).

| arm | cagr | vol | sharpe | maxdd | worst year | turnover |
|---|---|---|---|---|---|---|
| A_as_shipped | 9.28% | 10.37% | 0.943 | -12.54% | -0.94% | 1.260 |
| B_live_only | 8.93% | 10.27% | 0.918 | -12.54% | -0.94% | 1.255 |

Gap (as shipped minus live-only): **+0.35 pp** CAGR, **+0.00 pp** drawdown, turnover +0.005. The materiality line was fixed before the run at 0.2 pp.

### what the extra seat actually did

| | as shipped | live only |
|---|---|---|
| decisions | 84 | 84 |
| decisions holding a non-live key | 1 | 0 |
| of those, held next to its own live twin (2/5 of the book on one ETF) | 1 | 0 |
| of those, held without its twin | 0 | 0 |
| first / last double-held bar | 2021-08-25 / 2021-08-25 | None / None |
| decision bars whose composition differs between the arms | 1 (2 name-slot(s)) | |
| decision bars that differ only in name ORDER (same five names) | 3 | |

The file is priced identically to the live ETF: 4784 shared date(s) (2007-01-18..2026-09-22), max relative close difference **0**, so the defect is a double WEIGHT, not a differently adjusted series.

| 2021-08-25 | 511880, 515450, 513500, 510880_t73, 510880 | 511880, 515450, 513500, 510880, 511010 |

(above, each row: decision date | as-shipped book | live-only book)

### does the gap live in both halves

| half | as shipped cagr | live only cagr | gap |
|---|---|---|---|
| IS | 5.37% | 4.79% | +0.59 pp |
| OOS | 14.95% | 14.95% | +0.00 pp |

### the book at its last rebalance

Last rebalance **2026-11-11** on a panel whose tail bar is 2026-11-27. Live-only book: `511160`, `511580`, `159650`, `159651`, `511360`.

Held but priced on a stale bar: `159650` last bar 2026-11-25, 2 session(s) behind the panel tail 2026-11-27.

### how the second arm was allowed to reuse the first arm's features

Features are computed once on the superset panel and reindexed. `column_independence_proof()` recomputed 6 ranked factor(s) on a random 40-column sub-panel: max absolute difference **0** (bit-identical).

### verdict

`DOUBLE_SEAT_MOVED_MONEY` -- the book held the fake seat next to its live twin on 1 rebalance(s) (2021-08-25..2021-08-25, 2 of 5 slots on one ETF) and the CAGR gap vs the live-only panel is +0.35 pp with a +0.00 pp drawdown difference
<!-- END GENERATED -->
