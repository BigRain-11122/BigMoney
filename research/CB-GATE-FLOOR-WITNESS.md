# CB gate -- who decides the floor, and is that witness real?

Face: `scripts/cb_gate_floor_witness.py` | result: `results/cb_gate_floor_witness.json` | cutoff **2026-12-07** | generated 2026-12-08T11:04:25

## The question

`cb_gate_floor_occupancy` (r2601) found that a single close can deepen drawdown by **2.89pp**, which is **218.1%** of the 1.32pp kill window -- so the floor's position inside the window cannot be set. That answer rests on **one bar**. A conclusion resting on one bar is only as good as that bar, and three outcomes have opposite consequences: it is a data defect (the window is as settable as any other), it is real and the window survives (the verdict is about volatility, not about the panel), or it is real and the window collapses without it (the window was never a place, it was that afternoon).

## Verdict

**WINDOW_SURVIVES_ITS_DECIDING_BARS**

* the deciding bar is **2018-06-19** (previous bar 2018-06-15): drawdown 18.44pp -> 21.33pp in one close, **2.89pp** of deepening -- the bar jumps over the whole 1.32pp window in one step.
* its audit: **WITNESS_IS_A_REAL_MARKET_DAY** -- the median name returned -3.05% (percentile 0.42), 70 names, no |r|>35% print.
* the window's **upper edge is also a single close**: 2018-10-18 at 22.32pp sets hi=22.32pp (the empty band's deepest hole). Audit: **WITNESS_IS_NOT_A_MARKET_DAY** -- the cross-section's median return is at the 10.1 percentile, not the bottom 5%.

The two witnesses are different animals, and that is the useful part: the bar that jumps the window is a **market-wide crash** (the cross-section's median name fell that day), while the bar that sets the upper edge is an **ordinary down day** at the end of a slow bleed -- so the edge of this window is not a panic, it is where a grinding decline stopped. One is a step, the other is a floor.

### Does the window survive deleting its witnesses?

| counterfactual | window after | width | verdict |
|---|---|---|---|
| as published | 20.9939..22.3173pp | 1.3234pp | KILL_WINDOW_IS_1.32PP_WIDE |
| delete 2018-06-19 | 20.9939..22.3173pp | 1.3234pp | KILL_WINDOW_IS_1.32PP_WIDE |
| delete 2018-10-18 | 20.9939..22.2229pp | 1.2290pp | KILL_WINDOW_IS_1.23PP_WIDE |

The window is the parent's own object, re-derived with the parent's own function: deleting a witness carries the previous equity point over for one day and leaves every cell, floor and rule untouched, so the only thing that moves is that bar.

### What 1pp of line is worth

| floor | edge | first breach | dd at breach |
|---|---|---|---|
| 20.99pp | lower | 2018-06-19 | 21.33pp |
| 21.00pp | inside | 2018-06-19 | 21.33pp |
| 22.00pp | inside | 2018-10-16 | 22.09pp |
| 22.32pp | upper | never breached | -- |

Distance between consecutive candidate floors: 20.99->21.00pp: 0 bars ; 21.00->22.00pp: 79 bars ; 22.00->22.32pp: never bars. A floor at the **upper edge is never breached** -- not because it is safe, but because it sits at the deepest hole the book has ever printed, which is a fact known only afterwards.

## What this adds, and what it does not

* it names the bar, dates it, and audits it against the book's own cross-section (names on the day vs the year's own median, the cross-section's median return and its percentile, and the r2146 |r|>35% price-flip line);
* it re-runs the parent's window with each witness deleted, so "one bar decides" is tested rather than asserted;
* it prices each candidate floor in **bars** between first breaches -- the only resolution a close-driven kill rule fires at;
* it does **not** select a floor, write a ledger row, or touch a SEED: witness audit only -- nothing selected, no ledger row, no SEED, no cell becomes a rule
