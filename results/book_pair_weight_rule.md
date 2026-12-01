# Would you have found the split without peeking? -- 2026-11-30

*generated 2026-12-01T18:26:33+08:00 · window 2020-01-03 -> 2026-11-30 (1673 bars, the overlap of both books) · every arm scored from 2021-02-01 (1411 bars)*

**THE_RULE_LOSES_TO_HOLDING_THE_SPLIT** -- A rule that only knows the past picks monthly / expanding and earns Sharpe 1.126, against 1.258 for just holding the published 30/70 with the same quarterly move -- and against the 1.112 the page prints, which assumes the weight was known in advance and the wallet walked back to it every day for free. The rule held 50% convertible at the median, went all-in on one book 0% of the time, and sat 22pp away from the published split on average. It also loses to a plain 50/50, which needs no hindsight at all (that arm is scored below).

The published split is 30% convertible / 70% ETF, taken from `results/book_pair_blend.json` field `best.w_cb` (taken as published -- this face never re-picks it).

## The rule, walked forward (past-only picks, 10bp per side on every move)

| cadence | lookback | moves | CAGR | Sharpe | max DD | median w_cb | all-in share | changes | mean distance from 30% |
|---|---|---|---|---|---|---|---|---|---|
| monthly ** | expanding | 70 | 9.41% | 1.126 | -9.9% | 50% | 0% | 33 | 22pp |
| monthly | trailing3y | 70 | 8.53% | 1.023 | -11.0% | 50% | 1% | 41 | 20pp |
| quarterly | expanding | 23 | 8.88% | 1.088 | -9.9% | 50% | 0% | 15 | 21pp |
| quarterly | trailing3y | 23 | 9.29% | 1.114 | -9.9% | 50% | 0% | 18 | 19pp |
| annual | expanding | 5 | 6.88% | 0.856 | -10.1% | 55% | 0% | 4 | 25pp |
| annual | trailing3y | 5 | 8.03% | 0.931 | -10.1% | 60% | 0% | 4 | 24pp |

## What the weight actually was, beside the split you were shown

| arm | w_cb | moves | CAGR | Sharpe | max DD |
|---|---|---|---|---|---|
| published 30/70, quarterly move, paid | 30% | 23 | 10.00% | 1.258 | -9.3% |
| published 30/70, daily walk-back, free (the page's number) | 30% | 1410 | 9.94% | 1.259 | -9.3% |
| 50/50, quarterly move, paid | 50% | 23 | 9.27% | 1.194 | -13.1% |
| published 30/70, quarterly move, paid, FULL window | 30% | 27 | 9.53% | 1.111 | -9.3% |

Best rule (`monthly` / `expanding`): it held between 10% and 75% convertible, sat at 50% at the median, changed its mind 33 times over 70 decisions, and was all-in on a single book in 0% of them.

## The test with no machinery: pick on the first half, score the second

- best weight on 2020-01-06 -> 2023-06-16: **50%** convertible (first-half Sharpe 0.970)
- that weight on the second half (quarterly move, paid): Sharpe 1.099, CAGR 8.69%, max DD -13.1%
- the published 30/70 on the same half: Sharpe 1.341, CAGR 11.14%, max DD -9.3%
- the best weight with the second half's own data (not attainable, printed as the size of the prize): 15% convertible at Sharpe 1.391

## The arm that needs no hindsight at all

A neutral 50/50, which needs no hindsight about which split is best, earns Sharpe 1.194 -- more than the best past-only rule's 1.126. So the money the rule gives up is the churn's, not the weight's: it pays to move and still lands on a worse split.

## Does this face read the same books as the page?

- free daily walk-back on the full window: Sharpe 1.112 against the blend face's 1.112 (diff +0.0000, match)
- the same arm restricted to the scored window: 1.259 (diff +0.1463) -- that difference is the window, not the books.

## How to read it

- trailing Sharpe of the static-weight blend on the bars strictly up to the decision date (no cost inside the pick, the cost is charged when the wallet actually moves).
- the rule may not speak until it has 244 bars; the wallet is parked at 50/50 before that and every arm is scored only after the warm-up, so no arm is paid for the learning year.
- moving x from one book to the other is a sell of x and a buy of x, so each move pays 2x the moved share at 10bp per side.
- Not in this cost: tax, bid-ask on the underlying names, the whole-lot grid, and the gap between a fund's NAV and its traded price.

## Unverified

- the cadence and the lookback are picked on the same window they are scored on -- a reader adopting either should expect less than the printed number
- the trailing Sharpe the rule maximises is itself noisy: with one year of warm-up the first picks rest on few bars and flip easily
- each parent's own unverified list still applies (etf pool survivorship, the cb book's close-fill assumption, its 2026 drawdown being one regime)
- tax, the underlying bid-ask and the whole-lot grid are not in this cost
- the 6.9-year overlap contains one ETF-only regime; a rule tested only inside it cannot be shown to survive an ETF bad year

