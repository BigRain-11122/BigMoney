# No-trade band on the ETF book: the cost is not at the rank boundary

**Face** `results/etf_book_no_trade_band.json` · tool `scripts/etf_book_no_trade_band.py`
(`run` / `selftest` / `check`) · machine bm-c · evidence cutoff **2026-12-11**
**Verdict `NO_TRADE_BAND_DOES_NOT_PAY`** — 0 of 6 frozen arms clear the line.

## The question, in money

The production candidate trades 5 names every 20 bars and pays 10bp per unit of turnover.
Measured on its own engine, that is **1.0712 turnover per rebalance = 1.35pp of NAV per
year**. The classic fix for a top-n rule is a no-trade band: keep an incumbent unless a
challenger is clearly better (i.e. unless the incumbent falls below rank `5 + slack`). If
the book's turnover were rank-boundary churn, the band would take most of that 1.35pp back
for free. It does not.

## What was measured (frozen before the run)

Bond-free universe (equity + commodity + convertible, 1,550 names), the nobond book's own
composite score, n_hold=5, rebal=20, cost 10bp, vol target 8%, **entry_lag=1** (decision on
close, held from the next open). Arms: `slack ∈ {0,1,2,3,5,8}`. Book window 2020-01-01 →
2026-12-11; IS ≤ 2023-12-31; OOS > 2023-12-31. The `slack=0` hook is asserted
**bit-identical** to the plain top-5 rule (max |diff| = 0 over 1,647 bars), so the hook
plumbing itself moves nothing.

| slack | turnover | cut | CAGR | IS | OOS | MDD | cost saved | CAGR forgone (full / OOS) | verdict |
|---|---|---|---|---|---|---|---|---|---|
| — (base) | 1.0712 | — | 10.35% | 4.55% | 18.75% | -9.86% | — | — | — |
| 1 | 1.0236 | 4.4% | 10.33% | 5.10% | 17.88% | -9.86% | 0.06pp/yr | 0.02 / 0.87pp | BAND_TOO_SMALL |
| 2 | 0.9992 | 6.7% | 9.95% | 4.41% | 18.01% | -9.83% | 0.09pp/yr | 0.40 / 0.74pp | BAND_COSTS |
| 3 | 0.9552 | 10.8% | 10.12% | 5.09% | 17.40% | -9.83% | 0.15pp/yr | 0.23 / 1.35pp | BAND_COSTS |
| 5 | 0.8943 | 16.5% | 9.82% | 4.74% | 17.17% | -9.83% | 0.22pp/yr | 0.53 / 1.58pp | BAND_COSTS |
| 8 | 0.8158 | 23.8% | 9.29% | 3.83% | 17.22% | -10.45% | 0.32pp/yr | 1.06 / 1.53pp | BAND_COSTS |

Frozen line: BAND_PAYS iff turnover cut ≥ 20.0% **and** full-window CAGR give ≤ 0.10pp
**and** OOS CAGR give ≤ 0.25pp (closed intervals; Sharpe does not enter the verdict).

## Three things this face establishes

1. **The gentlest band already costs 0.87pp out of sample.** slack=1 removes only 4.4% of
   turnover (saving 0.06pp/yr of cost) and gives up 0.87pp of OOS CAGR. At ¥1,000,000 the
   net is about **+400 CNY/yr** — inside the noise of any one rebalance. At the 5.70M
   capacity it is ~2,280 CNY/yr, still under 2.5bp of the book.
2. **There is a hard ceiling on what a band can reach.** Keeping a name all the way to rank
   13 (slack=8) still only removes **23.8%** of turnover. The book's turnover is therefore
   not boundary churn: names leave because they *fall far*, not because they slipped one
   place. A band is the wrong instrument for this cost.
3. **The band's cost lands where the money is.** IS it is roughly free (4.41–5.10% vs
   4.55%), OOS it is not (17.17–18.01% vs 18.75%). Hysteresis keeps yesterday's winners one
   cycle too long in exactly the regime that pays the book.

## Where the 1.35pp actually goes (so the next attempt aims better)

Turnover 1.07 per rebalance with 5 equal-weight names is a wide re-write of the book, and
the band cannot touch it. The levers that can are the ones already priced elsewhere:
rebalance length and holding width (`etf_robust_grid_books`, `etf_book_width_impact_toll`),
per-name quotation width (the toll is per name, not per rate), and the execution caliber
(`etf_book_rebalance_cost_price`). This face closes the "just add hysteresis" branch with a
number rather than an opinion.

## Limits, printed not argued away

- Turnover is the engine's own one-sided weight change; a two-sided/round-trip reading would
  be ~2× and the cost column scales with it but the *comparison* between arms does not move.
- The band is a selection rule only; it is not combined with the vol target being re-fit, and
  no arm is allowed to lever up.
- 2020-2023 is a low-return phase for this book (4.55%), so the IS/OOS split is doing real
  work here and is the reason the verdict is gate-3 rather than gate-2.
- Survivorship in the ETF universe is unchanged from every other face in this family.

**Next (≤48h, first contention-free window):** register the chain leg + smoke leg for this
face (shared-face writes were refused this round: contention probe rc3, three hosts) and
carry the band verdict into the production candidate's docstring so the next reader does not
re-derive it.
