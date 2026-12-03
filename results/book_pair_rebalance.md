# Keeping the wallet at its weight -- 2026-12-02

*generated 2026-12-03T07:40:41+08:00 · window 2020-01-03 -> 2026-12-02 (1675 bars, the overlap of both books)*

**REBALANCE_PAYS** -- Rebalancing quarterly pays: Sharpe 1.127 against 1.105 for holding, after 0.01pp of cost drag, with 27 moves over the window (0.05 one-way turnover per year); what the paid cadence buys is the paper number: the blend face's 1.129 assumes the wallet is walked back to 30/70 every day, and the best paid cadence lands at 1.127 -- so the edge is the price of not drifting, not a second source of return

Target: 30% convertible / 70% ETF, taken from `results/book_pair_blend.json` field `best.w_cb` -- this face does not re-pick it.

## Each cadence, after the cost of moving

Cost: 10bp per side; a move of x is a sell of x plus a buy of x, so each rebalance pays 2x of the traded share.

| cadence | moves | turnover/yr | CAGR | Sharpe | max DD | worst year | max drift | cost drag (pp CAGR) |
|---|---|---|---|---|---|---|---|---|
| hold | 0 | 0.00 | 9.43% | 1.105 | -8.6% | -3.4% | 8.5pp | 0.00 |
| every20 | 83 | 0.08 | 9.60% | 1.120 | -9.0% | -3.9% | 4.5pp | 0.02 |
| monthly | 83 | 0.08 | 9.58% | 1.120 | -9.0% | -3.9% | 4.7pp | 0.02 |
| quarterly | 27 | 0.05 | 9.67% | 1.127 | -9.0% | -3.8% | 5.2pp | 0.01 |
| semiannual | 13 | 0.04 | 9.68% | 1.121 | -8.8% | -3.7% | 7.4pp | 0.01 |
| annual | 6 | 0.03 | 9.72% | 1.123 | -8.6% | -3.4% | 7.2pp | 0.01 |

Left alone: left alone from 2020-01-03 to 2026-12-02, a 30/70 wallet ends at 25.3/74.7 and at its worst carried 8.5pp away from target -- that drift is what a paid cadence buys back.

## Does this face read the same books as the blend page?

- This face's daily, zero-cost arm: Sharpe 1.129 against the blend face's 30/70 1.129 (diff -0.0000, match).
- what the paid cadence buys is the paper number: the blend face's 1.129 assumes the wallet is walked back to 30/70 every day, and the best paid cadence lands at 1.127 -- so the edge is the price of not drifting, not a second source of return.

## Does a different per-side rate change the ranking?

| cost per side | holding Sharpe | best cadence | cadence Sharpe | cadence ahead? |
|---|---|---|---|---|
| 5bp | 1.105 | quarterly | 1.127 | yes |
| 10bp | 1.105 | quarterly | 1.127 | yes |
| 20bp | 1.105 | quarterly | 1.126 | yes |

## Does paying to rebalance move the answer away from the target weight?

| convertible share | hold | every 20 | quarterly | annual | best cadence |
|---|---|---|---|---|---|
| 10% | 1.076 | 1.075 | 1.078 | 1.076 | quarterly |
| 20% | 1.107 | 1.111 | 1.117 | 1.113 | quarterly |
| 30% ** | 1.105 | 1.120 | 1.127 | 1.123 | quarterly |
| 40% | 1.065 | 1.092 | 1.100 | 1.097 | quarterly |
| 50% | 0.994 | 1.029 | 1.037 | 1.037 | annual |
| 60% | 0.905 | 0.940 | 0.948 | 0.951 | annual |
| 70% | 0.810 | 0.841 | 0.847 | 0.851 | annual |
| 80% | 0.720 | 0.741 | 0.745 | 0.749 | annual |
| 90% | 0.638 | 0.648 | 0.650 | 0.653 | annual |

Best cell under cost: 30% convertible on `quarterly` at Sharpe 1.127; the target weight is 30%. Cost does not move the weight choice.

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

