# Two books, one wallet -- 2026-11-30

*generated 2026-12-01T18:23:52+08:00 · window 2020-01-03 -> 2026-11-30 (1673 bars, the overlap of both books)*

**DIVERSIFICATION_PAYS** -- Splitting the wallet beats either book on its own: 30% convertible / 70% ETF gives Sharpe 1.112 (vs 0.557 and 1.002), worst year -4.6%, max drawdown -9.3%; the two books move together on the daily tape (corr 0.0881) and go down in 23% of months together -- read the gain as +0.11 Sharpe, not as insurance

## What each book does on its own

| book | arm | CAGR | Sharpe | max DD | vol | worst year | years |
|---|---|---|---|---|---|---|---|
| dual-low convertible | n_hold=20 rebal=20 cost=10bp phase=0 | 6.51% | 0.557 | -22.6% | 12.93% | -19.6% | 6.908 |
| bond-free ETF | nobond_vt08 vol_target=8% n_hold=5 rebal=20 cost=10bp entry_lag=1 | 10.35% | 1.002 | -9.9% | 10.45% | 2.3% | 6.908 |

Full-history, outside this window (printed so the overlap is not misread as the book): cb 7.45% / SR 0.767 over 2007-07-12..2026-12-01.

Reconciliation: the edge weights land on the parents read here (w=0 -> 10.36% vs etf 10.35%, match); (w=1 -> 6.52% vs cb 6.51%, match).

Parent reproduction (this face's rerun vs the parent's own published number, pp): cb CAGR 0.0 Sharpe 0.0 DD 0.0; etf CAGR 0.0 Sharpe 0.0.

## Does splitting pay?

| convertible share | ETF share | CAGR | Sharpe | max DD | vol | worst year | turnover/yr |
|---|---|---|---|---|---|---|---|
|    0% |   100% | 10.36% | 1.014 | -9.9% | 10.45% | 2.3% | 1.07 |
|   10% |    90% | 10.09% | 1.066 | -9.1% | 9.60% | -0.0% | 1.42 |
|   20% |    80% | 9.80% | 1.103 | -8.5% | 8.96% | -2.4% | 1.77 |
|   30% ** |    70% | 9.48% | 1.112 | -9.3% | 8.58% | -4.6% | 2.13 |
|   40% |    60% | 9.13% | 1.085 | -11.2% | 8.47% | -6.9% | 2.48 |
|   50% |    50% | 8.76% | 1.020 | -13.1% | 8.66% | -9.1% | 2.83 |
|   60% |    40% | 8.37% | 0.930 | -15.0% | 9.13% | -11.3% | 3.19 |
|   70% |    30% | 7.94% | 0.828 | -16.8% | 9.84% | -13.4% | 3.54 |
|   80% |    20% | 7.49% | 0.726 | -18.7% | 10.73% | -15.5% | 3.89 |
|   90% |    10% | 7.02% | 0.632 | -20.5% | 11.78% | -17.5% | 4.24 |
|  100% |     0% | 6.52% | 0.549 | -22.6% | 12.93% | -19.6% | 4.59 |

Correlation: daily 0.0881, monthly 0.1204; both books fall in 19 of 82 months (23%).

## What it takes to hold this split

- a 30% convertible sleeve needs the wallet to be at least 83,010 CNY before the twenty-name book fits in it at all (the cb book's own one-lot floor is 24,903 CNY for twenty names).
- Today's ETF picks (2026-11-30): 512040, 513140, 515650, 510980, 510760.

## How to read it

- The window is the overlap only (1673 bars). A blend cannot be priced on days one of the books does not exist, so this is a recent-years claim, not a 19-year one.
- Execution differs: signal at close t, filled at close t+1 vs decide at close t, own from the open of t+1.
- each parent already pays its own 10bp per side; the blend adds no rebalancing cost between books (not modelled -- a reader who moves money between them pays it).
- the etf book keeps a convertible sleeve, so a few convertible ETFs sit in both wallets -- the correlation is not independent by construction and is not claimed to be.

## Unverified

- no rebalancing cost between the two wallets is modelled
- the overlap window is 6.9 of cb's 19.4 years -- a blend is a recent-years claim
- the best weight is chosen on the same window it is scored on (in-sample pick): a reader who adopts it should expect less than the printed gain
- each parent's own unverified list still applies (survivorship in the etf pool, the cb book's close-fill assumption, its 2026 drawdown being one regime)

