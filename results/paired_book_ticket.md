# One wallet, two books -- the order list

generated 2026-12-02T22:24:51+08:00 | priced on bar 2026-12-02 | split 30% CB / 70% ETF (from the blend face)

> with one wallet and the 30/70 split the blend face calls best, what exactly do I buy -- lots, fees, and the cash that is left?

## What the two sleeves are on this bar

* ETF sleeve -- 5 names 510760, 510980, 510210, 512040, 513500, vol-target scale 0.5746, so 42.5% of *its own* budget sits in cash by design
* CB sleeve -- 20 names, one board lot each costs 86167 CNY of wallet before the sleeve fits at all

## Wallet ladder

| wallet CNY | verdict | ETF names | CB names | invested | cash | of which design cash | of which lot-grid cash |
|---|---|---|---|---|---|---|---|
| 50,000 | CB_SLEEVE_TOO_SMALL | 5/5 | 0/20 | 19,693 | 60.6% | 14890 | 30.8% |
| 86,167 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 56,563 | 34.3% | 25661 | 4.6% |
| 100,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 62,012 | 38.0% | 29780 | 8.2% |
| 200,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 126,950 | 36.5% | 59560 | 6.7% |
| 500,000 | HOLDS_WITH_STRAND | 5/5 | 20/20 | 336,976 | 32.6% | 148901 | 2.8% |
| 1,000,000 | HOLDS_THE_BLEND | 5/5 | 20/20 | 690,345 | 31.0% | 297802 | 1.2% |

### The published minimum is one yuan short

`book_pair_blend` prints a minimum wallet of **86,167.00 CNY** (25850.00 / 0.30, rounded to the yuan). At that wallet the CB sleeve budgets 25,850.10 CNY against a 25,850.00 CNY lot rung, so **20 of 20 names are held** -- the book is not the backtested book. At **86,167 CNY** all 20 hold. The difference is 0 CNY, and it is the whole point of printing a ticket instead of a ratio.

## How this page can be wrong

* prices are each parent's as-of close; a real order pays the next open plus impact
* the CB parent prices no broker bill, so this ticket's fee line is the ETF sleeve only
* the 30/70 split is sample-in optimal on the overlap (2020-01..2026-11) -- it is the blend face's best, not a law
* cash between the two sleeves is not rebalanced here; the blend face's own note says it models no transfer cost
* the CB sleeve's twenty names are chosen on one bar; names that leave the pool before the next rebalance are the book's problem, not the ticket's
