# The bond-free ETF book: where the money actually comes from

One question only: the published bond-free book earns ~15%/yr. Is that a business, or
three ETFs that happened to run? This face books every bar's return and every
rebalance's cost to the instrument that caused it, on a curve that is asserted
identical to the engine's own (`replica drift` below).

How to read the counterfactuals: "top 3 in cash" is the same book on the same dates
with the same weights, except those three slots earned nothing and paid no cost. It
forbids substitution by the 6th pick, so it is a lower bound on what losing those
names would really cost -- the honest direction for a fragility question.

Every number below is rendered by `python scripts/etf_book_instrument_concentration.py
write`; `... check` compares this block byte-for-byte, so a hand-edited digit fails
at the line it sits on.

<!-- BEGIN GENERATED (scripts/etf_book_instrument_concentration.py write) -->
| reading | value |
|---|---|
| book (all bars) | CAGR **15.08%**, vol 16.36%, Sharpe 0.966, maxDD -16.04% |
| 2020-2023 / 2024+ | 10.22% / 21.72% |
| distinct ETFs held | **122** (of a 1539-name bond-free universe) |
| names that made money | 72 of 122 |
| gross gains / gross losses | +153.39 log% / -43.59 log% |
| biggest single name | **6.97%** of all |contribution| |
| top-3 / top-5 names | 15.49% / 22.07% |
| effective number of bets | 48 (= 1/HHI, HHI 0.02081) |
| names needed for 80% of the gains | **30** |
| the book with the top name's slot in cash | 12.90% CAGR |
| ...top 3 in cash | 10.38% |
| ...top 5 in cash | 8.46% |
| where the money came from | equity 51.5%, commodity 46.5%, convertible 2.0% -- equity is overstated: it contains 7 gold ETFs |
| mean turnover per rebalance | 1.53 (129 legs over 2020-01-03..2026-11-27) |
| classifier defects found | **7** names (8.45% of |contribution|) listed as gold but labelled equity: 518600 金ETF广发, 518680 金ETF富国, 159830 金ETF天弘, 159831 金ETF嘉实 |

Top 12 names by gross log contribution (percent of the book's own log return, so the column sums to the total gross, not to 100):

| symbol | class | gross | cost | net | share of |contrib| | held (rebalances) |
|---|---|---|---|---|---|---|
| 518800 | commodity | +13.726% | -0.560% | +13.165% | 6.97% | 22 |
| 518880 | commodity | +9.149% | -0.721% | +8.429% | 4.64% | 24 |
| 159937 | commodity | +7.639% | -0.480% | +7.159% | 3.88% | 21 |
| 159934 | commodity | +6.649% | -0.520% | +6.128% | 3.38% | 21 |
| 159980 | commodity | +6.309% | -0.320% | +5.989% | 3.20% | 12 |
| 518600 | equity | +6.074% | -0.080% | +5.994% | 3.08% | 4 |
| 518660 | commodity | +5.808% | -0.080% | +5.728% | 2.95% | 2 |
| 518680 | equity | +5.554% | -0.160% | +5.394% | 2.82% | 5 |
| 513300 | equity | +4.777% | -0.080% | +4.697% | 2.43% | 3 |
| 513100 | equity | +4.777% | -0.320% | +4.456% | 2.42% | 12 |
| 159952 | equity | +4.380% | -0.080% | +4.300% | 2.22% | 2 |
| 159915 | equity | +4.338% | -0.080% | +4.258% | 2.20% | 2 |

Reproduction: replica drift vs `etf_robust_pf.open_to_open_equity` = 0.0e+00; attribution identity residual = 4.4e-11; at the upstream face's own cutoff (2026-11-27) this book gives 14.9036% vs published 14.9000% (diff 0.0036 pp).
<!-- END GENERATED -->

## Why this is the question worth asking

A book whose return is one name is a bet; a book whose return is spread over dozens of
names, each held for a handful of rebalances, is a rule. The two look the same in a
single CAGR number and behave completely differently when that one name stops working.
The HHI/`effective number of bets` row and the counterfactual ladder are the two
readings that separate them.

## What it does not say

It does not say the future looks like the past. It says which names the money came
from, and how much of the book's return survives their removal -- nothing about whether
the same names will keep trending. The universe is today's listed ETFs, so names that
were delisted are invisible (survivorship), which biases the count of held names up,
not down.
