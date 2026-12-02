# Two books, one wallet -- 2026-12-02

*generated 2026-12-03T05:46:48+08:00 · window 2020-01-03 -> 2026-12-02 (1675 bars, the overlap of both books)*

**DIVERSIFICATION_PAYS** -- Splitting the wallet beats either book on its own: 30% convertible / 70% ETF gives Sharpe 1.129 (vs 0.574 and 1.012), worst year -3.8%, max drawdown -9.0%; the two books move together on the daily tape (corr 0.0873) and go down in 23% of months together -- read the gain as +0.12 Sharpe, not as insurance

## What each book does on its own

| book | arm | CAGR | Sharpe | max DD | vol | worst year | years |
|---|---|---|---|---|---|---|---|
| dual-low convertible | n_hold=20 rebal=20 cost=10bp phase=0 | 6.73% | 0.574 | -21.6% | 12.89% | -18.6% | 6.913 |
| bond-free ETF | nobond_vt08 vol_target=8% n_hold=5 rebal=20 cost=10bp entry_lag=1 | 10.45% | 1.012 | -9.9% | 10.44% | 2.4% | 6.913 |

Full-history, outside this window (printed so the overlap is not misread as the book): cb 8.46% / SR 0.832 over 2007-07-12..2026-12-02.

Reconciliation: the edge weights land on the parents read here (w=0 -> 10.47% vs etf 10.45%, match); (w=1 -> 6.74% vs cb 6.73%, match).

Parent reproduction (this face's rerun vs the parent's own published number, pp): cb CAGR 0.0 Sharpe 0.0 DD 0.0; etf CAGR 0.0 Sharpe 0.0.

## Does splitting pay?

| convertible share | ETF share | CAGR | Sharpe | max DD | vol | worst year | turnover/yr |
|---|---|---|---|---|---|---|---|
|    0% |   100% | 10.47% | 1.023 | -9.9% | 10.44% | 2.4% | 1.07 |
|   10% |    90% | 10.21% | 1.078 | -9.1% | 9.60% | 0.8% | 1.46 |
|   20% |    80% | 9.93% | 1.117 | -8.5% | 8.96% | -1.5% | 1.85 |
|   30% ** |    70% | 9.62% | 1.129 | -9.0% | 8.56% | -3.8% | 2.25 |
|   40% |    60% | 9.29% | 1.103 | -10.8% | 8.46% | -6.0% | 2.64 |
|   50% |    50% | 8.93% | 1.040 | -12.6% | 8.64% | -8.2% | 3.03 |
|   60% |    40% | 8.54% | 0.950 | -14.4% | 9.11% | -10.4% | 3.42 |
|   70% |    30% | 8.13% | 0.847 | -16.2% | 9.81% | -12.5% | 3.82 |
|   80% |    20% | 7.69% | 0.745 | -17.9% | 10.70% | -14.6% | 4.21 |
|   90% |    10% | 7.23% | 0.650 | -19.7% | 11.74% | -16.6% | 4.60 |
|  100% |     0% | 6.74% | 0.566 | -21.6% | 12.89% | -18.6% | 4.99 |

Correlation: daily 0.0873, monthly 0.1182; both books fall in 19 of 83 months (23%).

## What it takes to hold this split

- a 30% convertible sleeve needs the wallet to be at least 86,167 CNY before the twenty-name book fits in it at all (the cb book's own one-lot floor is 25,850 CNY for twenty names).
- Today's ETF picks (2026-12-02): 510760, 510980, 510210, 512040, 513500.

## How to read it

- The window is the overlap only (1675 bars). A blend cannot be priced on days one of the books does not exist, so this is a recent-years claim, not a 19-year one.
- Execution differs: signal at close t, filled at close t+1 vs decide at close t, own from the open of t+1.
- each parent already pays its own 10bp per side; the blend adds no rebalancing cost between books (not modelled -- a reader who moves money between them pays it).
- the etf book keeps a convertible sleeve, so a few convertible ETFs sit in both wallets -- the correlation is not independent by construction and is not claimed to be.

## Unverified

- no rebalancing cost between the two wallets is modelled
- the overlap window is 6.9 of cb's 19.4 years -- a blend is a recent-years claim
- the best weight is chosen on the same window it is scored on (in-sample pick): a reader who adopts it should expect less than the printed gain
- each parent's own unverified list still applies (survivorship in the etf pool, the cb book's close-fill assumption, its 2026 drawdown being one regime)

