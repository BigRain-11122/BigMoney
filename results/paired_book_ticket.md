# One wallet, two books -- the order list

generated 2026-12-11T01:58:03+08:00 | priced on bar 2026-12-10 | split 30% CB / 70% ETF (from the blend face)

> with one wallet and the 30/70 split the blend face calls best, what exactly do I buy -- lots, fees, and the cash that is left?

## What the two sleeves are on this bar

* ETF sleeve -- 5 names 512040, 159209, 515300, 159207, 159758, vol-target scale 0.6980, so 30.2% of *its own* budget sits in cash by design
* CB sleeve -- 20 names, one board lot each costs 96353 CNY of wallet before the sleeve fits at all

## Wallet ladder

| wallet CNY | verdict | ETF names | CB names | invested | cash | of which design cash | of which lot-grid cash |
|---|---|---|---|---|---|---|---|
| 50,000 | CB_SLEEVE_TOO_SMALL | 5/5 | 0/20 | 24,120 | 51.7% | 10570 | 30.6% |
| 96,353 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 71,419 | 25.9% | 20369 | 4.7% |
| 100,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 73,072 | 26.9% | 21140 | 5.8% |
| 200,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 147,522 | 26.2% | 42280 | 5.1% |
| 500,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 380,740 | 23.8% | 105700 | 2.7% |
| 1,000,000 | HOLDS_THE_BLEND | 5/5 | 20/20 | 774,520 | 22.5% | 211399 | 1.4% |

### The published minimum is one yuan short

`book_pair_blend` prints a minimum wallet of **96,353.00 CNY** (28905.80 / 0.30, rounded to the yuan). At that wallet the CB sleeve budgets 28,905.90 CNY against a 28,905.80 CNY lot rung, so **20 of 20 names are held** -- the book is not the backtested book. At **96,353 CNY** all 20 hold. The difference is 0 CNY, and it is the whole point of printing a ticket instead of a ratio.

## How this page can be wrong

* prices are each parent's as-of close; a real order pays the next open plus impact
* the CB parent prices no broker bill, so this ticket's fee line is the ETF sleeve only
* the 30/70 split is sample-in optimal on the overlap (2020-01..2026-11) -- it is the blend face's best, not a law
* cash between the two sleeves is not rebalanced here; the blend face's own note says it models no transfer cost
* the CB sleeve's twenty names are chosen on one bar; names that leave the pool before the next rebalance are the book's problem, not the ticket's
