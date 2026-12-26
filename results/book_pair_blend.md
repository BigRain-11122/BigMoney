# Two books, one wallet -- 2026-12-25

*generated 2026-12-26T20:20:56+08:00 · window 2020-01-03 -> 2026-12-25 (1692 bars, the overlap of both books)*

**DIVERSIFICATION_PAYS** -- Splitting the wallet beats either book on its own: 30% convertible / 70% ETF gives Sharpe 1.088 (vs 0.507 and 1.000), worst year -5.7%, max drawdown -9.0%; the two books move together on the daily tape (corr 0.0868) and go down in 23% of months together -- read the gain as +0.09 Sharpe, not as insurance

## What each book does on its own

| book | arm | CAGR | Sharpe | max DD | vol | worst year | years |
|---|---|---|---|---|---|---|---|
| dual-low convertible | n_hold=20 rebal=20 cost=10bp phase=0 | 5.82% | 0.507 | -24.6% | 12.88% | -23.0% | 6.976 |
| bond-free ETF | nobond_vt08 vol_target=8% n_hold=5 rebal=20 cost=10bp entry_lag=1 | 10.29% | 1.000 | -9.9% | 10.41% | 2.4% | 6.976 |

Full-history, outside this window (printed so the overlap is not misread as the book): cb 8.13% / SR 0.801 over 2007-07-12..2026-12-25.

Reconciliation: the edge weights land on the parents read here (w=0 -> 10.30% vs etf 10.29%, match); (w=1 -> 5.83% vs cb 5.82%, match).

Parent reproduction (this face's rerun vs the parent's own published number, pp): cb CAGR 0.0 Sharpe 0.0 DD 0.0; etf CAGR -0.03 Sharpe -0.2.

## Does splitting pay?

| convertible share | ETF share | CAGR | Sharpe | max DD | vol | worst year | turnover/yr |
|---|---|---|---|---|---|---|---|
|    0% |   100% | 10.30% | 1.011 | -9.9% | 10.40% | 2.4% | 1.07 |
|   10% |    90% | 9.97% | 1.057 | -9.1% | 9.56% | -0.2% | 1.47 |
|   20% |    80% | 9.61% | 1.086 | -8.5% | 8.93% | -3.0% | 1.86 |
|   30% ** |    70% | 9.23% | 1.088 | -9.0% | 8.54% | -5.7% | 2.26 |
|   40% |    60% | 8.82% | 1.053 | -11.3% | 8.43% | -8.3% | 2.65 |
|   50% |    50% | 8.38% | 0.982 | -13.6% | 8.63% | -10.9% | 3.05 |
|   60% |    40% | 7.92% | 0.887 | -15.8% | 9.09% | -13.4% | 3.44 |
|   70% |    30% | 7.43% | 0.781 | -18.0% | 9.80% | -15.9% | 3.84 |
|   80% |    20% | 6.92% | 0.678 | -20.2% | 10.69% | -18.3% | 4.24 |
|   90% |    10% | 6.39% | 0.583 | -22.4% | 11.73% | -20.7% | 4.63 |
|  100% |     0% | 5.83% | 0.499 | -24.6% | 12.88% | -23.0% | 5.03 |

Correlation: daily 0.0868, monthly 0.1207; both books fall in 19 of 83 months (23%).

## What it takes to hold this split

- a 30% convertible sleeve needs the wallet to be at least 91,566 CNY before the twenty-name book fits in it at all (the cb book's own one-lot floor is 27,470 CNY for twenty names).
- Today's ETF picks (2026-12-18): 512040, 510880, 159545, 159569, 515080.

## How to read it

- The window is the overlap only (1692 bars). A blend cannot be priced on days one of the books does not exist, so this is a recent-years claim, not a 19-year one.
- Execution differs: signal at close t, filled at close t+1 vs decide at close t, own from the open of t+1.
- each parent already pays its own 10bp per side; the blend adds no rebalancing cost between books (not modelled -- a reader who moves money between them pays it).
- the etf book keeps a convertible sleeve, so a few convertible ETFs sit in both wallets -- the correlation is not independent by construction and is not claimed to be.

## Unverified

- no rebalancing cost between the two wallets is modelled
- the overlap window is 6.9 of cb's 19.4 years -- a blend is a recent-years claim
- the best weight is chosen on the same window it is scored on (in-sample pick): a reader who adopts it should expect less than the printed gain
- each parent's own unverified list still applies (survivorship in the etf pool, the cb book's close-fill assumption, its 2026 drawdown being one regime)

