# QA -- cb_gate_floor_witness (round 2602, bm-c)

Face: `scripts/cb_gate_floor_witness.py`
Result: `results/cb_gate_floor_witness.json`
Card: `research/CB-GATE-FLOOR-WITNESS.md`
Cutoff: 2026-12-07 | generated 2026-12-08T11:0x

## What was asked

r2601 ended with **LINE_IS_DECIDED_BY_ONE_BAR**: one close can deepen drawdown by
2.89pp = 218% of the 1.32pp kill window, so a floor cannot be set inside it. That
verdict rests on a single bar, and a verdict resting on one bar is only as good as
that bar. Three outcomes have opposite consequences:

1. the bar is a data defect (unit split / bad print) -- then the window is as
   settable as any other and r2601 must be withdrawn;
2. the bar is a real market day and the window survives its removal -- the verdict
   is a fact about volatility, not about the panel;
3. the bar is real but the window collapses without it -- the window was never a
   place, it was that one afternoon.

This face names the witnesses, audits them, and re-runs the parent's own window
with each one deleted.

## What the numbers say

- **witness = 2018-06-19** (prior bar 2018-06-15, 06-18 was 端午): drawdown
  18.44pp -> 21.33pp in one close, **2.8865pp** — it steps over the entire 1.32pp
  window in one bar.
- **witness audit = WITNESS_IS_A_REAL_MARKET_DAY**: 70 convertible names that day
  vs a 2018 median of 72 (share 0.97), the cross-section's median name returned
  **−3.05%** (percentile **0.42%** of 4,716 days), and **0** names printed
  |r| > 35% (the r2146 price-flip line). No defect signature: neither a thin bar
  nor a flip.
- **the upper edge is also one close**: 2018-10-18 at 22.3173pp sets hi. Its
  audit is **WITNESS_IS_NOT_A_MARKET_DAY** -- that day's cross-section sits at the
  10.1 percentile, i.e. the edge of this window is where a **slow bleed stopped**,
  not a panic day.
- **counterfactuals** (delete the bar, carry the prior equity point, re-derive with
  the parent's `arm_b_verdict` over all eight cells):
  | dropped | window | width | verdict |
  |---|---|---|---|
  | -- (base) | 20.9939..22.3173 | 1.3234pp | KILL_WINDOW_IS_1.32PP_WIDE |
  | 2018-06-19 | 20.9939..22.3173 | 1.3234pp | KILL_WINDOW_IS_1.32PP_WIDE (bit-identical) |
  | 2018-10-18 | 20.9939..22.2229 | 1.2290pp | KILL_WINDOW_IS_1.23PP_WIDE |
- **verdict = WINDOW_SURVIVES_ITS_DECIDING_BARS**. The window is not an artifact of
  one afternoon: deleting the crashing bar moves nothing (it is not the deepest
  bar -- it is the *fastest* bar), and deleting the deepest bar costs 0.094pp of
  width. Both candidate floors (21, 22) stay inside.
- **what 1pp of line is worth** (first-breach dates on the adopted empty-band path):
  21.00pp breaches **2018-06-19**, 22.00pp breaches **2018-10-16** -- **79 bars
  (~4 months)** apart; 22.32pp (the upper edge) is **never breached**, because it
  sits at the deepest hole the book has ever printed, which is knowable only after
  the fact.

## Judgement

The r2601 verdict survives its own witness audit: the bar that decides the floor is
a real market-wide crash (2018 trade-war session on convertibles), not a bad print,
and the window does not need it to exist. What r2601 called "a line cannot be set"
should be read precisely as: **the line can be set, but each point of it buys or
costs about a quarter of a year of being alive, and the top of the window is the
deepest hole ever printed (therefore not a design choice, a hindsight datum).**

## Self-caught defects this round (all fixed before delivery)

1. `verdict_for()` read `cf["base"]["width_pp"]`, but `build()` stores
   `cf["base"]["window"]["width_pp"]` -- KeyError at run time, not at selftest time,
   because the selftest fixtures had the same wrong shape. Fixed in the function
   **and** in the three selftest fixtures (a fixture that mirrors the bug cannot
   catch it).
2. `check()` had a leftover expression
   `abs(ed["dd_pp"] - upstream.get("parent_deepest_pp", ed["dd_pp"]) * 0 + w["hi_pp"])`
   which subtracts the same number from itself -- it reported
   "edge 22.317317pp is not the window's upper edge 22.317317pp", i.e. a red that
   could never say yes. Replaced with three honest comparisons (edge vs hi, edge vs
   the parent's deepest hole, edge vs the parent's deepest date). This is r1850's
   family again: a check that cannot say yes is not a check.
3. Two prose defects in the card: a literal `%%` that never went through a format
   operator, and "the median name fell -3.05%" (double negative). Both fixed, card
   regenerated.
4. Span label printed `n/a bars` for the never-breached pair; now prints `never`.

## Not verified (honest)

- the audit thresholds (`codes_share_min=0.90`, `tail_pct=0.05`) are set here, not
  calibrated against an external standard -- they are sentence-level sanity checks,
  and the verdict does not hinge on them (the witness passes at 0.97/0.42%, far
  inside either line);
- the counterfactual replaces one equity point and keeps everything after it, which
  is "that day did not happen", not "the book would have traded differently"; a path
  that re-enters positions after a crash would differ;
- only the empty band's drawdown path is swept for witness/edge; the seven band
  cells' own witnesses were not separately audited (their holes are all shallower
  than the empty band's by construction);
- the 22.32pp "never breached" reading is a property of this sample and is reported
  as a hindsight datum, not as a safe setting.

## Round context (budget)

S0: `fleet/machine.json` = **bm-c**; `repo_write_contention --lookback-min 45` =
**rc0 PEER_IDLE_ALIVE** (peers idle, 0 repo writes) -> shared faces writable;
`orphan_face_probe` = orphans 1 (read-only report, not killed), cleared 2.
S0.5: `fleet/orders` 119 files vs 275 acks, **0 new orders in December**, no
unacked order newer than 11-27; `fleet/inbox` empty.
S1: `smoke_reuse_probe` = **SMOKE_FINISHED 877 legs / 877 pass / 0 fail**
(2026-12-08T09:27:19) -- adopted per r2412, not re-run.
S6: chain **IN_FLIGHT** under another host (progress i=211->212 in 40s, done 207/510)
-- did **not** start a second slice (r2223/r2411); non-chain legs run instead:
`pool_dualrun_reconcile` **ZERO-DRIFT** (749 entries, streak 51),
`attrition_ledger_guard` **CLEAN** (4 ledgers, 3 historical shrinks healed).
S7: task/loop/heartbeat checks at close-out; see round report.

Accounting: round report 1 + state 1 + heartbeat 1 = 3 places (faces/QA not counted).
