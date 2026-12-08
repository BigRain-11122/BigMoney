# QA -- cb_gate_floor_occupancy (round 2601, bm-c)

Face: `scripts/cb_gate_floor_occupancy.py`
Result: `results/cb_gate_floor_occupancy.json`
Card: `research/CB-GATE-FLOOR-OCCUPANCY.md`
Cutoff: 2026-12-07 | generated 2026-12-08T10:29

## What was asked

r2596 ended with: "the only open question left is whether the account actually runs
anything in the 21-22% floor band -- that is a capital question, not a grid one."
This face answers it at the resolution a kill rule fires at: bars, not years.

## Checklist

| item | verdict | evidence |
|---|---|---|
| self-test | PASS 18/18 | `python scripts/cb_gate_floor_occupancy.py selftest` |
| face re-derives | CHECK OK | `... check` -> window 20.99..22.32pp, empty band 72 bars / 9 episodes, one-bar jump 2.89pp, cross-face=True |
| window cross-face | PASS | re-derived here from the same cells; equals `results/cb_gate_floor_funding.json` arm_b.window to 1e-6pp |
| verdict re-derives | PASS | `verdict_for()` shared by writer and check; tampering the verdict string -> CHECK FAILED (rc1) |
| internally consistent tamper | PASS | shifting both window edges +0.5pp -> CHECK FAILED (window != parent, episodes above the floor, width mismatch) |
| occupancy arithmetic | PASS | episode bars == in-window + below-window bars, per cell (check leg 2) |
| ladder vs occupancy | PASS | window split (3 + 58 + 11) == 72 in-window bars (check leg 5b) |
| evidence_cutoff present | PASS | top-level field = 2026-12-07 |
| nothing selected | PASS | no ledger row, no SEED, no rule adopted; card says so explicitly |
| fixtures quarantined | PASS | `results/_quarantine/occupancy_tamper_*.json` (3 files, tamper copies only) |

## Numbers the card prints (all derived from the stored tables)

- empty band (adopted, band = 0pp): 72 bars / 110 calendar days inside the window,
  9 episodes, longest 40 bars / 64 days; deepest hole 22.32pp on 2018-10-18;
  current depth 11.33pp at the cutoff; 0 bars below the window's far edge.
- one-bar deepening below the floor: **2.89pp = 218% of the 1.32pp window**;
  3 bars jump at least half the window.
- every 5-35pp band cell reaches the window for exactly 1 bar and never breaches
  the window's top floor at all -> the band removes the breach, it does not delay it.
- verdict: **LINE_IS_DECIDED_BY_ONE_BAR**.

## Self-caught during the round

1. `jump_stats` had the sign inverted (drawdown is stored negative, so deepening is
   `dd[i-1] - dd[i]`); the first self-test run passed it because the empty deepen list
   returned 0 -- L5/L6 caught it, fixed in both `jump_stats` and `_deepen_list`.
2. L4 assumed each bucket holds exactly one synthetic bar; 1.1pp and 1.9pp share the
   1-2 bucket -- test rewritten to assert 2 and to keep 2.1/3.1 apart.
3. `bars_in_window` originally counted `|dd| >= lo` with no upper bound while the ladder
   split was bounded by `hi`; the two disagreed by the past-the-window bars. Split into
   `bars_in_window` / `bars_below_window` and both check legs updated.
4. the card printed a literal `%%` (a plain string passed to `A()`, not a format call);
   fixed and the page re-derived.

## Not run this round (and why)

`repo_write_contention.py --lookback-min 45` returned **rc3 CONTENTION** (peer hosts
pid 8656 / pid 4568 interactive, 85 shared faces written before this round). Per r1907
only new-file faces were landed this round: the S6 chain (shared science faces) was not
run, and `compute_audit` / `pool_dualrun_reconcile` / `attrition_ledger_guard` were
skipped for the same reason. All four faces of this product are new files.

## Round number

撞号让路：他窗 2026-12-08T10:14:26 已用 round 2600（commit 88d4b2d0a6），本窗后到让号取 2601
