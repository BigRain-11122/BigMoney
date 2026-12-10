# One wallet, two books -- the order list

generated 2026-12-10T15:18:04+08:00 | priced on bar 2026-12-09 | split 30% CB / 70% ETF (from the blend face)

> with one wallet and the 30/70 split the blend face calls best, what exactly do I buy -- lots, fees, and the cash that is left?

## What the two sleeves are on this bar

* ETF sleeve -- 5 names 512040, 159209, 510100, 159207, 159758, vol-target scale 0.6715, so 32.9% of *its own* budget sits in cash by design
* CB sleeve -- 20 names, one board lot each costs 96542 CNY of wallet before the sleeve fits at all

## Wallet ladder

| wallet CNY | verdict | ETF names | CB names | invested | cash | of which design cash | of which lot-grid cash |
|---|---|---|---|---|---|---|---|
| 50,000 | CB_SLEEVE_TOO_SMALL | 5/5 | 0/20 | 23,147 | 53.7% | 11499 | 30.7% |
| 96,542 | PARTIAL | 5/5 | 19/20 | 68,333 | 29.2% | 22202 | 6.2% |
| 100,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 71,433 | 28.5% | 22997 | 5.6% |
| 200,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 144,973 | 27.5% | 45994 | 4.5% |
| 500,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 371,385 | 25.7% | 114985 | 2.7% |
| 1,000,000 | HOLDS_THE_BLEND | 5/5 | 20/20 | 754,195 | 24.6% | 229970 | 1.6% |

The 30% sleeve holds all twenty convertible names only from **96,542 CNY** upward (one lot of each = 28963).

### The published minimum is one yuan short

`book_pair_blend` prints a minimum wallet of **96,542.00 CNY** (28962.60 / 0.30, rounded to the yuan). At that wallet the CB sleeve budgets 28,962.60 CNY against a 28,962.60 CNY lot rung, so **19 of 20 names are held** -- the book is not the backtested book. At **96,542 CNY** all 19 hold. The difference is 0 CNY, and it is the whole point of printing a ticket instead of a ratio.

## How this page can be wrong

* prices are each parent's as-of close; a real order pays the next open plus impact
* the CB parent prices no broker bill, so this ticket's fee line is the ETF sleeve only
* the 30/70 split is sample-in optimal on the overlap (2020-01..2026-11) -- it is the blend face's best, not a law
* cash between the two sleeves is not rebalanced here; the blend face's own note says it models no transfer cost
* the CB sleeve's twenty names are chosen on one bar; names that leave the pool before the next rebalance are the book's problem, not the ticket's
