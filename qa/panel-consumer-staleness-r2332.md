# QA -- r2332 panel-consumer staleness census

## Completion checklist (this firm's list)

| item | verdict | evidence |
|---|---|---|
| new runnable artifact | PASS | `scripts/panel_consumer_staleness.py` (run / check / selftest) |
| a face a reader can open | PASS | `results/panel_consumer_staleness.json` + `.md` (rendered, not hand-copied) |
| selftest, with negative controls | PASS | 15/15, see below |
| check is cheap and honest | PASS | 0.6 s in-chain; it says what it cannot see |
| wired into the chain | PASS | `Tools/s6_chain_bmc.py` leg `panel_consumer_staleness`; `--only` run 1/1 rc0 |
| a fresh number for the money line | PASS | `etf_book_year_gate` re-derived: ADMIT, OOS SR 1.7317, CAGR 11.37% |
| honest about what is not done | PASS | research doc "what this round did not repair" |

## Selftest legs (15/15 PASS)

Classification:
1. `STALE` + rc3 → drift
2. `face missing` + rc3 → drift
3. unrelated rc3 → `unlabeled`, never drift (r1850 contract)
4. rc0 without a drift word → ok
5. drift word beats rc0 (a stale face is never read clean)
6. `naming_line` quotes the drift sentence
7. an unlabeled failure quotes its last real line, never blank and never a traceback frame
8. a GBK child sentence survives decoding (mojibake would hide the drift)

Discovery:
9. keeps the panel importer that can be asked
10. keeps the silent importer, flagged not askable
11. drops a script that does not import the panel
12. does not list itself

`check()`:
13. passes a face that still describes this tree
14. goes STALE when the lane moved past the tail the census was taken on
15. fails a face whose bucket table contradicts its own rows / whose panel module hash moved

## Negative control actually run

`check()` was driven against three deliberate corruptions of its own face (lane tail moved to
1999-01-01, bucket table zeroed, panel module hash replaced) — all three returned rc3 and
named the specific corruption. Without this the guard could have been permanently green
(r1282 family).

## Numbers this round measured

- 199 panel importers, 81 askable, 73 answered in 45 s, 50 ok / 20 stale / 3 unlabeled / 8 slow.
- 13 of the 20 stale faces are named somewhere in the chain text; 7 are not named at all.
- `etf_book_year_gate` re-derived 2026-11-30 (56 s) → ADMIT.
- `etf_book_width_return` did not finish inside 150 s → reported as not run, still stale.
- `etf_book_size_rulers_decision` receipt `IDENTITY_BROKEN` vs re-derive
  `SIZE_IS_A_RULER_CHOICE` → self-disagreement, a defect (band_ruler/k_grid identity family).

## Not run this round (honest)

- Full S6 chain (429 legs).
- `etf_book_band_ruler` / `k_grid` identity re-derivation (the known upstream of the
  size-ruler disagreement).
- The 3 unlabeled checks' wording repair and the 8 slow checks' cheap-question redesign.
