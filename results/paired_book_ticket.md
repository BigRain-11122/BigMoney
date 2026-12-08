# One wallet, two books -- the order list

generated 2026-12-08T11:33:11+08:00 | priced on bar 2026-12-07 | split 30% CB / 70% ETF (from the blend face)

> with one wallet and the 30/70 split the blend face calls best, what exactly do I buy -- lots, fees, and the cash that is left?

## What the two sleeves are on this bar

* ETF sleeve -- 5 names 515300, 512040, 515020, 512820, 159887, vol-target scale 0.6513, so 34.9% of *its own* budget sits in cash by design
* CB sleeve -- 20 names, one board lot each costs 95500 CNY of wallet before the sleeve fits at all

## Wallet ladder

| wallet CNY | verdict | ETF names | CB names | invested | cash | of which design cash | of which lot-grid cash |
|---|---|---|---|---|---|---|---|
| 50,000 | CB_SLEEVE_TOO_SMALL | 5/5 | 0/20 | 22,417 | 55.1% | 12204 | 30.8% |
| 95,500 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 67,595 | 29.2% | 23309 | 4.8% |
| 100,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 69,697 | 30.3% | 24407 | 5.9% |
| 200,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 141,614 | 29.2% | 48815 | 4.8% |
| 500,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 366,140 | 26.8% | 122037 | 2.4% |
| 1,000,000 | HOLDS_THE_BLEND | 5/5 | 20/20 | 741,057 | 25.9% | 244075 | 1.5% |

### The published minimum is one yuan short

`book_pair_blend` prints a minimum wallet of **95,500.00 CNY** (28650.00 / 0.30, rounded to the yuan). At that wallet the CB sleeve budgets 28,650.00 CNY against a 28,650.00 CNY lot rung, so **20 of 20 names are held** -- the book is not the backtested book. At **95,500 CNY** all 20 hold. The difference is 0 CNY, and it is the whole point of printing a ticket instead of a ratio.

## How this page can be wrong

* prices are each parent's as-of close; a real order pays the next open plus impact
* the CB parent prices no broker bill, so this ticket's fee line is the ETF sleeve only
* the 30/70 split is sample-in optimal on the overlap (2020-01..2026-11) -- it is the blend face's best, not a law
* cash between the two sleeves is not rebalanced here; the blend face's own note says it models no transfer cost
* the CB sleeve's twenty names are chosen on one bar; names that leave the pool before the next rebalance are the book's problem, not the ticket's
