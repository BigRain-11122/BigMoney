# QA -- cb_dual_low_credit_face (round 2649, bm-c)

Face: `scripts/cb_dual_low_credit_face.py`
Result: `results/cb_dual_low_credit_face.json`
Card: `research/CB-DUAL-LOW-CREDIT-FACE.md`
Cutoff: 2026-12-08 | generated 2026-12-09T09:5x

## What was asked

`cb_dual_low` has consumed a rating field since r2171 and no face has ever used
it. `cb_issue_size_capacity` states the boundary explicitly: issue size is
fixed at issuance and therefore not look-ahead, *unlike a rating snapshot*.
This face asks the question the parent could not: **what credit quality is the
dual-low book buying, and does the low-grade corner actually pay?**

## What the numbers say

- **Today's top-10 (2026-12-08) is investment grade only**: AAA 2, AA+ 3, AA 3,
  AA- 1, A+ 1, A/A- 0, low/spec 0 -- low-grade weight **0.000**, verdict
  `INVESTMENT_GRADE_ONLY`.
- **The pool is 163 eligible names out of 176 traded** (80-200 band + deep-ITM
  cut); the book is 10 of 163, a ~16x breadth.
- **The last 12 grid rebalances tell a different story**: low/spec counts were
  `3,5,3,2,3,3,3,3,3,2,2,1` -- 11 of 12 held at least one, three held half the
  book (mean 27.5%). Today's zero is a market state, not a property of the
  signal.
- **Per-bucket 20-bar forward medians have no monotone credit premium**:
  AA- **+0.118%** is the best bucket, AAA +0.076%, A+ +0.019%, A/A- -0.039%,
  low/spec **-0.155%** with a **46.6%** win rate (the only sub-50% bucket).
  The low/spec *mean* is positive only because a few survivors re-rate
  violently -- a tail, not a premium.
- **n = 702,775 bond-bars**, extremes (< -90% / > +150%) counted and dropped:
  0 dropped, because the 80-200 band already excludes the stale-quote
  distressed prints (the earlier exploratory pass that did not apply the band
  printed an 18x "recovery" and a fake 1,836% mean -- the band is doing real
  work here).

## Verification

- `selftest`: **13/13 PASS** -- bucket mapping incl. `sti` suffix / A vs A- /
  CCC / missing; dual-low arithmetic; eligible pool (80 kept, 79 dropped, 200
  kept, 201 dropped, deep-ITM 131@0.5% dropped); top-N ordering with a code
  tie-break; composition weights sum to 1; fwd-20 uses the 20th bar ahead;
  extreme bounds; stale gate fires on asof mismatch.
- `run`: rewrites `results/cb_dual_low_credit_face.json`, verdict
  `INVESTMENT_GRADE_ONLY`, asof 2026-12-08.
- `check`: **CHECK OK** (asof, top set/order, composition counts, weights to
  1e-12, weights sum).
- Self-caught during the first selftest: the top-N leg asserted `['a','c']` on
  a hand-computed fixture where a=130, b=130, c=155 -- the tie means b, not c.
  The assertion was wrong, not the code; it was corrected and the leg now pins
  the tie-break explicitly.

## Boundaries (not verified / not claimed)

1. The rating is a **2026-11-14 snapshot**; the historical block is look-ahead
   by construction and is marked `look_ahead: true`. It is magnitude only.
2. No rating floor is proposed -- that is a strategy decision (it changes the
   signal) and needs its own prereg + backtest.
3. `issue_size` is issuance size, not current outstanding.
4. No cost, no execution, no capacity here; those live in the parent and
   `cb_issue_size_capacity`.
5. The 10-bar grid's last date before the cutoff is 2026-11-27; today's book is
   a same-day cross-section, not a scheduled rebalance signal.
