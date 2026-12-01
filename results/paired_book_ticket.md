# One wallet, two books -- the order list

generated 2026-12-01T01:44:16+08:00 | priced on bar 2026-11-30 | split 30% CB / 70% ETF (from the blend face)

> with one wallet and the 30/70 split the blend face calls best, what exactly do I buy -- lots, fees, and the cash that is left?

## What the two sleeves are on this bar

* ETF sleeve -- 5 names 512040, 513140, 515650, 510980, 510760, vol-target scale 0.8592, so 14.1% of *its own* budget sits in cash by design
* CB sleeve -- 20 names, one board lot each costs 86400 CNY of wallet before the sleeve fits at all

## Wallet ladder

| wallet CNY | verdict | ETF names | CB names | invested | cash | of which design cash | of which lot-grid cash |
|---|---|---|---|---|---|---|---|
| 50,000 | CB_SLEEVE_TOO_SMALL | 5/5 | 0/20 | 29,625 | 40.7% | 4930 | 30.9% |
| 86,400 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 73,376 | 15.0% | 8518 | 5.2% |
| 100,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 81,397 | 18.6% | 9859 | 8.7% |
| 200,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 166,575 | 16.7% | 19719 | 6.9% |
| 500,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 439,339 | 12.1% | 49296 | 2.3% |
| 1,000,000 | HOLDS_THE_BLEND | 5/5 | 20/20 | 891,110 | 10.9% | 98593 | 1.0% |

### The published minimum is one yuan short

`book_pair_blend` prints a minimum wallet of **86,400.00 CNY** (25920.00 / 0.30, rounded to the yuan). At that wallet the CB sleeve budgets 25,920.00 CNY against a 25,920.00 CNY lot rung, so **20 of 20 names are held** -- the book is not the backtested book. At **86,400 CNY** all 20 hold. The difference is 0 CNY, and it is the whole point of printing a ticket instead of a ratio.

## How this page can be wrong

* prices are each parent's as-of close; a real order pays the next open plus impact
* the CB parent prices no broker bill, so this ticket's fee line is the ETF sleeve only
* the 30/70 split is sample-in optimal on the overlap (2020-01..2026-11) -- it is the blend face's best, not a law
* cash between the two sleeves is not rebalanced here; the blend face's own note says it models no transfer cost
* the CB sleeve's twenty names are chosen on one bar; names that leave the pool before the next rebalance are the book's problem, not the ticket's
