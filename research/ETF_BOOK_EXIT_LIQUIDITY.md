# ETF book: the gate is only on the way in

**Question.** Every name this book holds passed a 20-bar median turnover gate of 2000 万元 on the bar it was ranked. Nothing checks the same number on the bar it is sold. How often is the book asked to exit into a name it would not be allowed to buy, how long does the queue last, and what is the wait worth?

**Panel.** 1565 funds x 5310 bars, 2005-02-23..2026-12-25, 169 quote flips repaired (the production panel's own repair, imported not copied).

**Arm.** declared fill (score held one bar back, close t -> open t+1); as-coded not measured.

## Reading

| phase | start | holds | positions | exit below gate | no bar | deferred | outside cap | share below | mean defer (bars) | drag (pp/yr) |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 84 | 1008 | 40 | 0 | 14 | 26 | 3.97% | 10.57 | +0.423 |
| 1 | 2020-01-09 | 84 | 1008 | 47 | 0 | 19 | 28 | 4.66% | 6.68 | +0.105 |
| 2 | 2020-01-16 | 84 | 1008 | 47 | 0 | 13 | 34 | 4.66% | 7.69 | +0.014 |
| 3 | 2020-01-23 | 83 | 996 | 36 | 0 | 12 | 24 | 3.61% | 10.33 | +0.290 |

Totals over 4020 positions: 170 exits below the buy gate (4.23%), 0 with no bar at all, 112 that never found a qualifying bar inside 20 bars.

**Verdict: `MIXED_ACROSS_PHASES`** (mean share below gate 0.0423, mean drag 0.208 pp/yr, range 0.0137..0.4226).

The two readings behind that verdict, printed separately because the frozen rule requires both to be small (or both to be large) before it names a side:

- **incidence**: 4.23% of held positions must be sold on a bar where the name would not pass the buy gate -- above the no-constraint line (2%), below the real-gate line (5%);
- **price**: the wait is worth +0.21 pp/yr on average and every phase sits inside +-0.57 pp of zero, so the queue is real but the money is not in it;
- **the censored tail**: 112 of 4020 positions (2.79%) never found a qualifying bar inside 20 bars at all and are counted as outside_cap, not as a zero return -- those are forced holds, and they are the half of this face the panel cannot price.

## 它量的是什么，不是什么

- the deferral is weight x (open[t']/open[exit] - 1): an attribution of stuck capital, not a re-priced equity curve
- a position that never clears the gate inside 20 bars is outside_cap, never 0
- drag_pp_per_year = 100 x summed contribution / that phase's own span in years
- the gate is read off the same `amt` panel the ranking uses (imported from `etf_composite_pf.MIN_AMT`, not retyped), so a reader can check the two faces cut at the same number;
- a below-gate reading is not a death: the name can come back, and the deferral prices exactly that wait instead of assuming a total loss;
- what is NOT measured here: the size of the order relative to turnover (impact), the bid-ask spread, and any name that stopped existing inside the hold -- the panel has no dead funds (E352 prices that half as a budget).

## 复跑

```
python scripts/etf_book_exit_liquidity.py run
python scripts/etf_book_exit_liquidity.py --check
python scripts/etf_book_exit_liquidity.py --selftest
```
