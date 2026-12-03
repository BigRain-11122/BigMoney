# How many bets is this book really making?

Five equal-weight slots read as a diversified portfolio. The six factors are all cross-sectional price shape, so a defensive rebalance can fill all five slots with bond and cash funds -- one bet wearing five tickers. This page measures how many independent bets the book actually carries and prices the obvious repair: a per-class slot cap on the same engine, same cost, same execution.

Method: class bets = `1 / sum(p_class^2)` over the slots; return bets = participation ratio of the held names' daily covariance eigenvalues; diversification ratio = `sum(w_i sigma_i) / sigma_portfolio`. Class map = the published `A.classify` (keyword then realised-vol cut).

<!-- AUTO:BETS -->
### arms (same engine, same 8 bp/side, rebal 20, n_hold 5)

| arm | rule | cagr | vol | sharpe | maxdd | worst year | turnover | at book vol (k) |
|---|---|---|---|---|---|---|---|---|
| A_published | published top-5 | 8.90% | 10.27% | 0.916 | -12.54% | -0.94% | 1.255 | 8.90% (1.00x) |
| B_cap2 | at most 2 slots per class | 7.86% | 7.76% | 1.054 | -9.74% | -3.83% | 1.264 | 10.39% (1.32x) |
| C_cap1 | at most 1 slot per class | 7.21% | 7.73% | 0.976 | -13.18% | -7.38% | 1.245 | 9.55% (1.33x) |

### how many bets, really

| measure | median | p10 | p90 | min | max | n |
|---|---|---|---|---|---|---|
| class bets (slots) | 1.92 | 1.47 | 2.78 | 1.00 | 2.78 | 84 |
| return bets (cov) | 1.22 | 1.01 | 1.90 | 1.00 | 2.65 | 84 |
| diversification ratio | 1.18 | 1.02 | 1.46 | 1.00 | 2.09 | 84 |

Five slots in one class count as **1.00** bet by construction; five slots in five classes count as **5.00**. Reformulations cannot move a slot-based number without changing the class map, which is the published map.

**6 of 84 rebalances (7.1%) put all five slots in a single asset class.**

### verdict

`FREE_DIVERSIFICATION` -- B_cap2 at the book's own volatility earns +1.49 pp CAGR and buys back +2.80 pp of drawdown (sharpe +0.138) -- capping slots costs nothing a holder can feel
<!-- /AUTO:BETS -->
