# Keeping the wallet at its weight -- 2026-12-25

*generated 2026-12-26T20:34:49+08:00 · window 2020-01-03 -> 2026-12-25 (1692 bars, the overlap of both books)*

**REBALANCE_PAYS** -- Rebalancing quarterly pays: Sharpe 1.087 against 1.069 for holding, after 0.01pp of cost drag, with 27 moves over the window (0.05 one-way turnover per year); what the paid cadence buys is the paper number: the blend face's 1.088 assumes the wallet is walked back to 30/70 every day, and the best paid cadence lands at 1.087 -- so the edge is the price of not drifting, not a second source of return

Target: 30% convertible / 70% ETF, taken from `results/book_pair_blend.json` field `best.w_cb` -- this face does not re-pick it.

## Each cadence, after the cost of moving

Cost: 10bp per side; a move of x is a sell of x plus a buy of x, so each rebalance pays 2x of the traded share.

| cadence | moves | turnover/yr | CAGR | Sharpe | max DD | worst year | max drift | cost drag (pp CAGR) |
|---|---|---|---|---|---|---|---|---|
| hold | 0 | 0.00 | 9.07% | 1.069 | -8.6% | -5.0% | 8.5pp | 0.00 |
| every20 | 84 | 0.08 | 9.21% | 1.080 | -9.0% | -5.7% | 4.5pp | 0.02 |
| monthly | 83 | 0.08 | 9.19% | 1.080 | -9.0% | -5.7% | 4.7pp | 0.02 |
| quarterly | 27 | 0.05 | 9.28% | 1.087 | -9.0% | -5.6% | 5.2pp | 0.01 |
| semiannual | 13 | 0.04 | 9.30% | 1.083 | -8.8% | -5.4% | 7.4pp | 0.01 |
| annual | 6 | 0.02 | 9.36% | 1.087 | -8.6% | -5.0% | 7.2pp | 0.01 |

Left alone: left alone from 2020-01-03 to 2026-12-25, a 30/70 wallet ends at 24.3/75.7 and at its worst carried 8.5pp away from target -- that drift is what a paid cadence buys back.

## Does this face read the same books as the blend page?

- This face's daily, zero-cost arm: Sharpe 1.088 against the blend face's 30/70 1.088 (diff +0.0000, match).
- what the paid cadence buys is the paper number: the blend face's 1.088 assumes the wallet is walked back to 30/70 every day, and the best paid cadence lands at 1.087 -- so the edge is the price of not drifting, not a second source of return.

## Does a different per-side rate change the ranking?

| cost per side | holding Sharpe | best cadence | cadence Sharpe | cadence ahead? |
|---|---|---|---|---|
| 5bp | 1.069 | quarterly | 1.088 | yes |
| 10bp | 1.069 | quarterly | 1.087 | yes |
| 20bp | 1.069 | quarterly | 1.086 | yes |

## Does paying to rebalance move the answer away from the target weight?

| convertible share | hold | every 20 | quarterly | annual | best cadence |
|---|---|---|---|---|---|
| 10% | 1.056 | 1.054 | 1.058 | 1.057 | quarterly |
| 20% | 1.080 | 1.081 | 1.087 | 1.086 | quarterly |
| 30% ** | 1.069 | 1.079 | 1.087 | 1.087 | quarterly |
| 40% | 1.021 | 1.042 | 1.052 | 1.053 | annual |
| 50% | 0.943 | 0.972 | 0.981 | 0.986 | annual |
| 60% | 0.849 | 0.878 | 0.886 | 0.893 | annual |
| 70% | 0.750 | 0.775 | 0.782 | 0.790 | annual |
| 80% | 0.657 | 0.674 | 0.679 | 0.685 | annual |
| 90% | 0.573 | 0.581 | 0.583 | 0.587 | annual |

Best cell under cost: 30% convertible on `quarterly` at Sharpe 1.087; the target weight is 30%. Cost does not move the weight choice.

## How to read it

- moving an amount x from one book to the other is a sell of x and a buy of x -- the round trip is 2x the per-side rate, and each parent already pays its own 10bp inside its published series.
- the move is charged at the close of the bar the cadence fires, after that day's return; a reader who moves at the next open pays the same 2x on a slightly different price.
- Not in this cost: tax, bid-ask on the underlying names, the whole-lot grid, and the spread between a fund's NAV and its traded price.

## Unverified

- the cadence is picked on the same window it is scored on (in-sample pick): a reader who adopts it should expect less than the printed edge
- each parent's own unverified list still applies (etf pool survivorship, the cb book's close-fill assumption, its 2026 drawdown being one regime)
- the move is charged at the bar close, not at the open a reader would use
- tax, the underlying bid-ask and the whole-lot grid are not in this cost
- a 2x per-side round trip is the stated floor; a real desk moving size pays more

