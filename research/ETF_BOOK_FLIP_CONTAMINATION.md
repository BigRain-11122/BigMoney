# ETF book -- quote-flip contamination in its published numbers

Evidence cutoff 2026-12-10 · production rule untouched · repair = `etf_equity_alpha.repair_flips` (imported, not re-written)

## The answer

169 flip prints on the panel move the book's own numbers by +1.14pp of annual return, +1.18pp of drawdown and +0.279 of Sharpe (full history) -- and the worst day it publishes, -4.68% on 2025-07-07, is one of them: on repaired prices the worst day is -2.87%

Verdict: **MATERIAL** (band: 0.50pp CAGR / 0.50pp drawdown / 0.10 Sharpe).

## The panel

1658 symbols x 5299 bars; **169** flip prints flattened (159 of 1658 symbols carry at least one, on 126 distinct days).

| window | bars | | CAGR | Sharpe | max drawdown | worst day |
| --- | --- | --- | --- | --- | --- | --- |
| full_history | 1554 | raw | 6.43% | 1.043 | -6.85% | -4.68% (2025-07-07) |
| full_history | 1554 | clean | 7.57% | 1.322 | -5.67% | -2.87% (2025-04-23) |
| full_history | 1554 | **delta** | **+1.14pp** | **+0.279** | **+1.18pp** | |
| since_inception | 584 | raw | 16.10% | 0.988 | -12.92% | -9.66% (2025-07-07) |
| since_inception | 584 | clean | 21.29% | 1.328 | -12.92% | -6.07% (2025-04-23) |
| since_inception | 584 | **delta** | **+5.19pp** | **+0.340** | **+0.00pp** | |

## The ten deepest prints on the panel

| symbol | date | print |
| --- | --- | --- |
| 510150 | 2021-05-31 | -91.6% |
| 159943 | 2021-10-22 | -91.5% |
| 510180 | 2009-05-21 | -90.2% |
| 511220 | 2023-01-16 | -90.1% |
| 510580 | 2021-07-19 | -90.1% |
| 159975 | 2021-01-29 | -90.0% |
| 511030 | 2021-01-11 | -90.0% |
| 159909 | 2021-03-11 | -89.7% |
| 510030 | 2021-06-21 | -87.7% |
| 159970 | 2025-12-22 | -83.1% |

## What this does and does not say

* Nothing was changed in the production path. This face measures the cost of leaving it unchanged; the repair decision is a separate, deliberate one because it moves every published number of the book at once.
* The clean arm is the same rule on the same dates with the flip prints read as flat days -- not a different strategy, and not a better backtest.
* A deeper drawdown under raw prices is the tell: a phantom -50% print in a held name looks exactly like a real crash to any statistic that only sees returns.
* The absolute levels in each row are **this face's own construction** (the production rule over the bars where the index exists). They are not the ticket's metrics block, which is built differently, and this face makes no claim to reproduce it -- only the raw/clean delta is being measured here. The same code, the same dates, one panel difference.
