# ETF book — is the declared fill a price anyone could have traded?

* face: `results/etf_book_fill_feasibility.json` · script: `scripts/etf_book_fill_feasibility.py`
* evidence cutoff: **2026-12-09** · declared grid: R20, top 12, bond-free pool (1,548 names), 84 decision bars 2020-01-02..2026-12-09
* siblings: `ETF_BOOK_EXIT_LIQUIDITY.md`（卖不掉）/ `ETF_BOOK_OPEN_SLICING.md`（分批）/ `ETF_BOOK_OVERNIGHT_GAP.md`（成交前信息）/ 本面（**成交价在不在**）

## The question

The production card sizes the book off its *declared* fill: rank on bar d's close, buy at bar
d+1's **open** (`etf_composite_pf.run_next_open`). Every execution question the book has been
asked so far was about size or timing. None asked whether the price it fills at existed — an
open sealed at the daily limit is not an expensive fill, it is an absent one, and the card
would be crediting a fill that never happened.

## What is measured (fill bar only)

For every name the declared grid buys at open(d+1):
`gap = open(d+1) / close(d) - 1`; sealed if `gap >= 0.097` (10% board tier, the family's own
near-limit tolerance) — the 20% tier (`0.197`) is printed separately. The same on the sell
side (`gap <= -0.097`). A fill bar with **no open print** is counted, never guessed (the engine
silently falls back to that bar's close, so that name earns a zero intraday leg).

Frozen verdict (written before this script's first run; the 2% material line is the
exit-liquidity sibling's own "not a constraint" line, borrowed not tuned):

| condition | word |
|---|---|
| any sealed open (either side, either tier) | `SEALED_LIMIT_TOUCHES_THE_FILL` |
| no sealed open, but missing prints > 2% of fills | `FILL_PRICE_IS_NOT_ALWAYS_THERE` |
| neither | `DECLARED_FILL_IS_FEASIBLE_ON_THIS_PANEL` |

## Readings

| item | reading |
|---|---|
| buy fills | 639 |
| sell fills | 627 |
| sealed-up opens (10% / 20% tier) | **0 / 0** |
| sealed-down opens (10% / 20% tier) | **0 / 0** |
| missing open print at a buy fill | **1** (0.079% of 1,266 fills) |
| buy open-gap p50 / p99 / max | 0.00% / +1.90% / **+2.96%** |
| sell open-gap p01 / min | -2.04% / **-2.76%** |
| by year (sealed) | 2020..2026 all 0; the single missing print is 2022 |

**Verdict: `DECLARED_FILL_IS_FEASIBLE_ON_THIS_PANEL`.**

The worst open gap on either side over six years is ±2.96% — three times inside the 10%
tier — so the book has never transacted at an open that was at or near the price limit.
The one missing print (2022) is 0.08% of fills against a 2% line.

## Why this matters for the card

The card's headline rests on a fill it *declares* rather than one it observed
(`research/ETF_BOOK_LOOKAHEAD_AUDIT.md` already priced the as-coded arm as untradeable).
Three execution assumptions now have separate faces: the size is buyable (capacity), the
timing costs what it costs (slicing / overnight gap), and the price exists (this face).
For the 1,266 fills the book has booked since 2020, the third one is not where the money is.

## What this does and does not settle

* It settles that on this panel the book never needed an open at the limit — a sealed fill is
  not a hidden cost in the 8.28% declared arm.
* It does **not** price impact, spread, or the depth at the open: a +2.9% open gap can still be
  thin. Those live in the capacity faces.
* It does **not** say the book makes money, and it changes no weight, no gate and no cost.
* The volume leg is **not** loaded (the engine's `build_panel` returns no volume face); a bar
  with no print is covered by the missing-open counter. Disclosed in the face's `limits` block.
* **Design disclosure**: a throwaway probe (`results/_r2685bmc_entry_fill_probe.py`, gitignored)
  was run before this script existed, and it printed the same 0/594 sealed opens. The verdict
  words and the 2% line were then written from the sibling's convention, not fitted to that
  probe; a reader who wants the stricter order can read the probe as the pilot and this face as
  the census.

## 复跑

```
python scripts/etf_book_fill_feasibility.py run
python scripts/etf_book_fill_feasibility.py check     # CHECK OK 2026-12-10（counts/verdict/cutoff 三面复算）
python scripts/etf_book_fill_feasibility.py --selftest # 9/9
```
