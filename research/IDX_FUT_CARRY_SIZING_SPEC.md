# the carry sleeve's sizing ruler: adopted, with the roads not taken still priced

evidence cutoff: **2026-12-02** | source: `results/idx_fut_carry_capital_ladder.json` | decided 2026-11-17 in bm-c round 1779 | generated 2026-12-03T15:13:07+08:00

**Adopted: `A_keep_target_raise_capital`, target 8%, read as hard_cap_vol_le_target.**

> 8% is a RISK DIAL and not a fit (results/etf_vol_target_sweep.json, book n5: target 8% prints 11.49% CAGR / -10.56% maxDD / Sharpe 1.13 against 15.56% / -16.04% / 1.00 with no target -- Sharpe moves 0.08 while return and drawdown scale together, so the target sets the size of the drawdown, not the return). Raising it to 9% to make one contract fit would spend 1pp of drawdown tolerance for no return; the capital is the free variable and the risk number is a preference

The rule a reader can recompute:

> lots = floor(target_pct/100 * capital / ann_vol_of_one_lot_hedged); one lot needs ann_vol_of_one_lot_hedged / (target_pct/100) CNY of capital

What this decision does not change: the vol of the sleeve (no new measurement); the desk's recommended lots (an input, printed and marked, never rewritten); the 8% target itself (road B is printed with its price and not adopted).

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots the ruler allows |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 94,376 CNY | 80,000 CNY | **0** (0.8477) |

**ONE_LOT_IS_NOT_A_SMALL_ALLOCATION.** One lot is 94,376 CNY of annual vol -- more than this book's 80,000 CNY budget, so the rule buys nothing here. The first executable rung is **1,179,702 CNY** (+179,702); holding the desk's 4 lots inside the target would take 4,718,809 CNY.

- the desk's ticket: **4 lot(s)**, `OUT_OF_RULER` against this ruler, 4.7188x the budget
- A keep 8%, raise the capital: 0 lot(s) now, 1 lot at 1,179,702 CNY -- **ADOPTED**
- B keep 1,000,000 CNY, lower the target: 1 lot needs 9.4376% (that target buys 1 lot(s) here) -- not adopted
- C keep both: 0 lot(s) -- not adopted (this is what A reads at today's capital, not a separate road)

| capital rung | multiple of the book | lots |
|---|---|---|
| 1,000,000 | 1.0000x | 0 |
| 1,179,702 | 1.1797x | 1 |
| 2,359,404 | 2.3594x | 2 |

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots the ruler allows |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,622 CNY | 80,000 CNY | **0** (0.8545) |

**ONE_LOT_IS_NOT_A_SMALL_ALLOCATION.** One lot is 93,622 CNY of annual vol -- more than this book's 80,000 CNY budget, so the rule buys nothing here. The first executable rung is **1,170,281 CNY** (+170,281); holding the desk's 4 lots inside the target would take 4,681,122 CNY.

- the desk's ticket: **4 lot(s)**, `OUT_OF_RULER` against this ruler, 4.6811x the budget
- A keep 8%, raise the capital: 0 lot(s) now, 1 lot at 1,170,281 CNY -- **ADOPTED**
- B keep 1,000,000 CNY, lower the target: 1 lot needs 9.3622% (that target buys 1 lot(s) here) -- not adopted
- C keep both: 0 lot(s) -- not adopted (this is what A reads at today's capital, not a separate road)

| capital rung | multiple of the book | lots |
|---|---|---|
| 1,000,000 | 1.0000x | 0 |
| 1,170,281 | 1.1703x | 1 |
| 2,340,561 | 2.3406x | 2 |

Fractions of a lot are arithmetic; `lots` is what could be held. Nothing here re-derives volatility -- the per-lot numbers come from the ladder face, which takes them from `SIZING.json`.
