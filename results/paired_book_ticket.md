# One wallet, two books -- the order list

generated 2026-12-04T20:08:30+08:00 | priced on bar 2026-12-04 | split 30% CB / 70% ETF (from the blend face)

> with one wallet and the 30/70 split the blend face calls best, what exactly do I buy -- lots, fees, and the cash that is left?

## What the two sleeves are on this bar

* ETF sleeve -- 5 names 515300, 512040, 513140, 159207, 515020, vol-target scale 0.8370, so 16.3% of *its own* budget sits in cash by design
* CB sleeve -- 20 names, one board lot each costs 96283 CNY of wallet before the sleeve fits at all

## Wallet ladder

| wallet CNY | verdict | ETF names | CB names | invested | cash | of which design cash | of which lot-grid cash |
|---|---|---|---|---|---|---|---|
| 50,000 | CB_SLEEVE_TOO_SMALL | 5/5 | 0/20 | 29,050 | 41.9% | 5704 | 30.5% |
| 96,283 | PARTIAL | 5/5 | 19/20 | 79,234 | 17.7% | 10984 | 6.3% |
| 96,284 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 80,678 | 16.2% | 10984 | 4.8% |
| 100,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 83,008 | 17.0% | 11408 | 5.6% |
| 200,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 167,217 | 16.4% | 22816 | 5.0% |
| 500,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 431,612 | 13.7% | 57039 | 2.3% |
| 1,000,000 | HOLDS_THE_BLEND | 5/5 | 20/20 | 871,724 | 12.8% | 114079 | 1.4% |

### The published minimum is one yuan short

`book_pair_blend` prints a minimum wallet of **96,283.00 CNY** (28885.00 / 0.30, rounded to the yuan). At that wallet the CB sleeve budgets 28,884.90 CNY against a 28,885.00 CNY lot rung, so **19 of 20 names are held** -- the book is not the backtested book. At **96,284 CNY** all 20 hold. The difference is 1 CNY, and it is the whole point of printing a ticket instead of a ratio.

## How this page can be wrong

* prices are each parent's as-of close; a real order pays the next open plus impact
* the CB parent prices no broker bill, so this ticket's fee line is the ETF sleeve only
* the 30/70 split is sample-in optimal on the overlap (2020-01..2026-11) -- it is the blend face's best, not a law
* cash between the two sleeves is not rebalanced here; the blend face's own note says it models no transfer cost
* the CB sleeve's twenty names are chosen on one bar; names that leave the pool before the next rebalance are the book's problem, not the ticket's
