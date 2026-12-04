# Two books, one wallet -- 2026-12-03

*generated 2026-12-04T16:17:14+08:00 · window 2020-01-03 -> 2026-12-03 (1676 bars, the overlap of both books)*

**DIVERSIFICATION_PAYS** -- Splitting the wallet beats either book on its own: 30% convertible / 70% ETF gives Sharpe 1.128 (vs 0.572 and 1.012), worst year -3.9%, max drawdown -9.0%; the two books move together on the daily tape (corr 0.0873) and go down in 23% of months together -- read the gain as +0.12 Sharpe, not as insurance

## What each book does on its own

| book | arm | CAGR | Sharpe | max DD | vol | worst year | years |
|---|---|---|---|---|---|---|---|
| dual-low convertible | n_hold=20 rebal=20 cost=10bp phase=0 | 6.70% | 0.572 | -21.6% | 12.88% | -18.7% | 6.916 |
| bond-free ETF | nobond_vt08 vol_target=8% n_hold=5 rebal=20 cost=10bp entry_lag=1 | 10.45% | 1.012 | -9.9% | 10.44% | 2.4% | 6.916 |

Full-history, outside this window (printed so the overlap is not misread as the book): cb 8.45% / SR 0.831 over 2007-07-12..2026-12-04.

Reconciliation: the edge weights land on the parents read here (w=0 -> 10.47% vs etf 10.45%, match); (w=1 -> 6.71% vs cb 6.70%, match).

Parent reproduction (this face's rerun vs the parent's own published number, pp): cb CAGR 0.0 Sharpe -0.0 DD 0.0; etf CAGR 0.0 Sharpe 0.0.

## Does splitting pay?

| convertible share | ETF share | CAGR | Sharpe | max DD | vol | worst year | turnover/yr |
|---|---|---|---|---|---|---|---|
|    0% |   100% | 10.47% | 1.023 | -9.9% | 10.44% | 2.4% | 1.07 |
|   10% |    90% | 10.21% | 1.077 | -9.1% | 9.59% | 0.8% | 1.46 |
|   20% |    80% | 9.92% | 1.116 | -8.5% | 8.95% | -1.6% | 1.85 |
|   30% ** |    70% | 9.61% | 1.128 | -9.0% | 8.56% | -3.9% | 2.25 |
|   40% |    60% | 9.27% | 1.102 | -10.8% | 8.45% | -6.1% | 2.64 |
|   50% |    50% | 8.91% | 1.038 | -12.6% | 8.64% | -8.3% | 3.03 |
|   60% |    40% | 8.52% | 0.948 | -14.4% | 9.10% | -10.5% | 3.42 |
|   70% |    30% | 8.10% | 0.845 | -16.2% | 9.80% | -12.6% | 3.81 |
|   80% |    20% | 7.66% | 0.743 | -17.9% | 10.70% | -14.7% | 4.21 |
|   90% |    10% | 7.20% | 0.648 | -19.7% | 11.73% | -16.7% | 4.60 |
|  100% |     0% | 6.71% | 0.564 | -21.6% | 12.88% | -18.7% | 4.99 |

Correlation: daily 0.0873, monthly 0.1182; both books fall in 19 of 83 months (23%).

## What it takes to hold this split

- a 30% convertible sleeve needs the wallet to be at least 96,283 CNY before the twenty-name book fits in it at all (the cb book's own one-lot floor is 28,885 CNY for twenty names).
- Today's ETF picks (2026-12-02): 510760, 510980, 510210, 512040, 513500.

## How to read it

- The window is the overlap only (1676 bars). A blend cannot be priced on days one of the books does not exist, so this is a recent-years claim, not a 19-year one.
- Execution differs: signal at close t, filled at close t+1 vs decide at close t, own from the open of t+1.
- each parent already pays its own 10bp per side; the blend adds no rebalancing cost between books (not modelled -- a reader who moves money between them pays it).
- the etf book keeps a convertible sleeve, so a few convertible ETFs sit in both wallets -- the correlation is not independent by construction and is not claimed to be.

## Unverified

- no rebalancing cost between the two wallets is modelled
- the overlap window is 6.9 of cb's 19.4 years -- a blend is a recent-years claim
- the best weight is chosen on the same window it is scored on (in-sample pick): a reader who adopts it should expect less than the printed gain
- each parent's own unverified list still applies (survivorship in the etf pool, the cb book's close-fill assumption, its 2026 drawdown being one regime)

