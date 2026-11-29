# QA — paper slot restatement (half slots were filled in)

window: bm-c auxiliary round, 2026-11-29 13:0x +08:00
mode: **CONTENTION retreat** — `Tools/repo_write_contention.py --lookback-min 45` returned rc3
(2 hosts alive; peer `pid=52748` interactive, started 2026-11-28 22:58, last shared-face write
12:54:54, 15 faces). Per r1907 this round lands **new files only**: no shared face re-derived,
no chain re-run, no state/heartbeat/round-report write (the peer owns those while it works).

## What was asked, and what shipped

Started from the only red that says the books cannot be trusted:
`C5_paper_recon` = `verdict=BREACH` (24,238.82+ CNY of reader-vs-ledger gap across five
traders). Two faces already answer part of it:

- `scripts/paper_ledger_restatement_audit.py` → `LEDGER_RESTATES_SAME_BAR`: 9 events,
  −51,395.05 CNY rewritten, every reader gap closes against the restatement to the cent.
  It also states the limit it cannot cross: *"the paper books carry no trade tape, so this
  face reports the pocket, never the reason."*

So the open question was the one it left: **what shape was rewritten?** This round adds
`scripts/paper_slot_restatement_audit.py`, which reads the same two printings of the same
cutoff and names the size change.

## The answer

**verdict `HALF_SLOTS_WERE_FILLED_IN`** — 3 of 6 books, 6 holdings, +318,699.95 CNY of cost.

The book's own slot (the modal holding cost of a printing) doubles on the same cutoff:

| trader | slot on 2026-10-29 | slot on 2026-11-27 | multiple |
|---|---|---|---|
| COMPOSITE-CE-01 | 95,000.00 | 189,999.99 | x2.0000 |
| COMPOSITE-CE-02 | 59,349.99 | 118,700.00 | x2.0000 |
| VOLATILITY-CE-01 | 49,999.99 | 99,999.99 | x2.0000 |

and the holdings that doubled did so at **unchanged average cost** and landed exactly on the
new slot (e.g. COMPOSITE-CE-02 / 159920: 45,583.72 → 91,167.43 shares, cost 1.302 both
printings, cost value 59,350 → 118,699.99; the untouched names in that same book are all
118,700). A separate second buy at a different price would have moved the average cost and
would read `REPRICED`; it does not.

Still below the slot in today's printing: **COMPOSITE-CE-02 / 512800** (59,350.00, 0.5000 of
slot) — the top-up was partial within that book.

## Why it matters

Any paper return, drawdown or `months_tracked` measured on these books before 2026-11-28 was
measured on **half the position size** those books carry now. The figures are not wrong; they
are quoted in a different unit than the ledger uses today, and nothing on the ledger says so.

## Verification actually run

| gate | command | result |
|---|---|---|
| selftest (6 legs, incl. 2 negative controls) | `python scripts/paper_slot_restatement_audit.py selftest` | 6/6 PASS, rc0 |
| derive | `python scripts/paper_slot_restatement_audit.py run` | rc0, face written |
| idempotence | `python scripts/paper_slot_restatement_audit.py check` | `CHECK OK`, rc0 |
| contention probe | `python Tools/repo_write_contention.py --lookback-min 45` | rc3 CONTENTION (evidence `results/_repo_write_contention.bm-c.json`) |
| orphan probe | `python Tools/orphan_face_probe.py` | orphans=0 |

Negative controls in the selftest: a doubled holding whose average cost moved must read
`REPRICED` (not a top-up); a doubled holding that lands off the slot must read
`TOPPED_UP_TO_ODD_SIZE` (not a full slot).

## Not done, and why

- **`python -m smoke_test` did not finish.** The suite has no fast/partial mode (17,805 lines;
  its own notes put two single legs at 161.9s and 125.8s), so it cannot complete inside this
  turn's 5-minute command budget. It was killed mid-run at 294.8s having published
  **232 legs, 232 PASS, 0 FAIL, 0 UNVERIFIED** (`results\_smoke_r2243_aux.out.txt`, 29,187 B,
  last leg `product: etf_book_permission_persistence (how long a trim survives)`). That is a
  *partial* run, not a verdict for the suite, and it is reported as such. Re-running it also
  re-derives shared faces, which this round is barred from doing while the peer is live
  (r1907).
- **Stale progress face found and corrected.** Killing the run left `logs/smoke_progress.json`
  claiming `state="running"` on a dead pid (64408 — CIM and `Get-Process` both empty). Any
  reader would have believed a suite was in flight. Rewritten to `state="aborted"` keeping the
  run's own measured numbers and adding why; the file is untracked and gitignored
  (`.gitignore:19 logs/*`), a local runtime artifact.
- **My change cannot be what stops the suite:** `smoke_test.py` contains zero references to
  `paper_slot_restatement` (`rg -c` → no match), and the new face's own gates re-ran green
  after the commit (`CHECK OK`, rc0).
- **`C5_paper_recon` is not cleared by this round.** Its documented clear sequence is
  `strategy_scorecard.py` then `paper_equity_recheck.py`; `strategy_scorecard.py` carries the
  bm-a single-writer guard, so this box cannot re-derive it. The red stands until bm-a
  refreshes that face (or its reader learns to classify the gap as a stale upstream copy,
  which `scripts/block_red_ownership.py` already does).
- **No state / heartbeat / round-report row** was written (peer owns those files right now).
- **No claim about *why* the size changed.** PARTIAL_FILL topped up vs a lost fill vs a scale
  factor are indistinguishable without a trade tape; the face says so in its own boundary.

## Files

- `scripts/paper_slot_restatement_audit.py` (new, read-only w.r.t. books)
- `results/paper_slot_restatement_audit.json` (new face)
- `research/PAPER_SLOT_RESTATEMENT.md` (new readable page)
- `qa/paper-slot-restatement-contention-20261129.md` (this file)
