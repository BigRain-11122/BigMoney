# One schedule, two steps: the k leg that reads a different bar

source: `results/etf_book_k_identity_bar.json` @ 2026-12-10T00:06:29+08:00 | ticket `TICKET-2026-12-09.json`

**IDENTITY_STILL_BROKEN**

the leg and the ticket read the SAME step (2026-11-20, k=0.456630); whatever turned that leg red, it is not the bar, and this face's diagnosis does not apply.

## the two rows, from the schedule itself

| bar | k | what it is |
|---|---|---|
| 2026-11-20 | 0.456630 | what the leg reads (`book_decided_at` = 2026-12-09) |
| 2026-11-20 | 0.456630 | what the ticket published as `k_rule`, last step at or before 2026-12-09 |

A ticket of 1,000,000 CNY: the ticket's row sits **0.0000pp / 0.00 CNY** below the row the leg reads (signed -0.0000pp).

schedule tail (last three steps):

| bar | k | beta |
|---|---|---|
| 2026-09-17 | 0.456955 | 0.437680 |
| 2026-10-23 | 0.458398 | 0.436302 |
| 2026-11-20 | 0.456630 | 0.437991 |

The step between those two rows is not unusual: across 78 steps the median adjacent move is **0.2608pp**, the largest is **6.7261pp**, and **45** of the 77 steps are at least as large as this 0.179pp arc. A leg keyed to the wrong bar is red whenever the two bars straddle any step at all.

## the identity that actually holds

| leg | reads |
|---|---|
| ticket_k_rule_is_a_schedule_point | True |
| that_point_is_unique_on_the_schedule | True |
| that_point_is_the_last_step_at_or_before_the_priced_bar | True |
| the_leg_bar_has_a_step_of_its_own | True |
| both_values_come_from_one_schedule | True |
| the_ticket_row_and_the_leg_row_are_different_steps | False |
| the_two_steps_are_adjacent | False |

The strong form -- *the ticket's k is a distinct point on the schedule, and it is the last one at or before the bar the ticket prices* -- is what makes a size auditable. "Equals the step at whatever bar the reader picked" is not the same statement, and it is the one the red leg asks.

## what is downstream of this leg

| face | verdict | cutoff | why |
|---|---|---|---|
| `etf_book_size_rulers_decision.json` | SIZE_IS_A_RULER_CHOICE | 2026-12-09 | the same rule priced on the same panel lands between k=0.291915 and k=0.456630 (16.47pp of range, widest mover=denominator -11.02pp); the money sits inside that |
| `etf_book_rebalance_permission.json` | KEEP_SUPPORTED_BY_INDEPENDENT_PATH | 2026-12-09 | keeping k=0.402137 is supported by 3 independent path reading(s) (universe, window, window_x_universe); the permitting floor over all path readings is k=0.40213 |
| `etf_book_cut_order_gap.json` | ORDER_WITHIN_PERMISSION | 2026-12-09 | the ticket orders k=0.402137 (CNY 401,811) and the permission allows 0.402137 (CNY 401,811): no cut is owed on 2026-12-09 |
| `etf_book_k_gap.json` | FLOOR_CUT_THIS_SHEET | 2026-12-09 | - |

`etf_book_rebalance_permission` publishes UNREADABLE because the baseline cell it classifies carries this leg's verdict; `etf_book_cut_order_gap` then publishes UNREADABLE because a null `permitted_k` is not a permission. Both are consequences, not second opinions.

## the patch, in full

```diff
# scripts/etf_book_size_rulers_decision.py, inside run()
-    cells["baseline_published"], k_dec_bar, k_at_dec = baseline_cell(arms["published"], tk)
+    priced_bar = tk.get("base_bar") or tk.get("as_of") or tk.get("book_decided_at")
+    cells["baseline_published"], k_dec_bar, k_at_dec = baseline_cell(
+        arms["published"], dict(tk, book_decided_at=priced_bar))
+    # the leg must then read the step the ticket was priced on, not the roster decision

# why this is the right bar and not a tolerance: k moves only on a schedule step, so the
# step at or before base_bar IS the size in force on base_bar (step_in_force's own rule).
# Widening the leg's tolerance to a whole step (0.1pp) would also turn it green -- and
# would hide a genuine break between two adjacent rows. Fix the bar, keep the tolerance at
# the 6dp storage precision the ticket and the faces share.
```

Widening the leg's tolerance to a whole step (0.1pp) would also turn it green today. It would also hide a genuine break between two adjacent rows. Fix the bar; keep the tolerance at the 6dp storage precision the ticket and the faces share.

## what this does not claim

- it does not fix the leg: the shared science faces are held by another host this round
- it does not re-run the smoke legs: those must speak after the patch lands
- it says nothing about the 5 red legs outside the book family (r2062 counted them)
- adjacency is shown for this ticket only; the drift profile prices how common that arc is across all 78 steps, not how many tickets ever fell into it
