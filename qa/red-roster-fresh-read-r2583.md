# The red roster, re-read once, without touching a face (r2583, bm-c)

Written 2026-12-07 22:12 (+08:00) by the **duplicate body** on bm-c — an interactive
session that started at 22:05 while round 2583 was already in flight from the loop host
(pid 8656, started 09:57; its chain slices landed at 21:53 and 22:07). Under the
same-repo-one-writer law this body may land **new files only**: no shared face, no S6
chain re-run. So this card is the whole deliverable, and everything in it was produced
by reading faces, never by writing them.

Evidence files (both machine-scoped, both new):

* `results/smoke_red_triage.bm-c.json` — roster classification (re-run of
  `scripts/smoke_red_triage.py` against `logs/smoke_legs.json`, the 21:20 run)
* `results/smoke_red_recheck.bm-c.json` — per-leg re-ask (re-run of
  `scripts/smoke_red_recheck.py --budget 190 --timeout 45`, 24 legs, 10.9 s, **0 newly
  dirty paths**)

## What the last full smoke actually said

`smoke_reuse_probe` at 22:06 returned `SMOKE_FINISHED`: **879 legs, 853 pass, 24 fail**,
ts `2026-12-07T21:20:07` (`results/_smoke_r2583.out.txt`). Adopted, not re-run (r2412).

The roster's own words split it 1 / 4 / 19:

| class | n | what it means |
|---|---|---|
| CONTRADICTION | 1 | two numbers that should agree do not |
| STALE_OR_MISSING | 4 | a writer moved under the page; the chain pays it |
| UNCLASSIFIED | 19 | the leg's words match no word list — read by hand |

## What a fresh re-ask says (the part that saves the next round)

24 legs → **1 GREEN, 6 still red, 16 that cannot be re-asked at all**.

* **Healed since the smoke (1):** `product: etf_book_phase_atlas_arms` — its own
  `--selftest` now reads `147 legs, 0 failed`. The smoke graded it 60 minutes ago.
* **Red, and all but one say STALE (6):** `etf_book_supply_gate_decision` (STALE 9/10,
  moved=ticket_permission), `etf_book_permission_vs_size`
  (`results/etf_book_ticket_floor.json` moved `89912b7c…→0019e504…`),
  `etf_book_cash_roll_today` ("the book's permission face was rewritten since this
  instruction was written"), `etf_book_swap_toll` (trigger face re-derived),
  `etf_book_premium_choice` (the one honest red r2582 already named: tonight's NAV
  board is `null`), `ceo_live_usage`. Five of these six are the chain's own invoice —
  re-running the writers heals them, hand-fixing them does not (r1850).
* **Cannot be re-asked (16):** these legs are inline Python blocks in `smoke_test.py`
  (`check(name, not bad, …)`), so there is no `check`/`--check` entry to call; the tool
  reports `NO_CHECK_ENTRY` rather than run a bare `python scripts/x.py`, which in this
  repo means *run* (a writer). **Two thirds of the roster is therefore only answerable
  by a full 879-leg run.** That is the structural fact this round measured, and it is
  why the repair order cannot be established from a summary file alone.

## The two legs that are not STALE, read down to the artefact

1. `product: etf_book_premium_forward (every bucket re-derives)` → **RED_OTHER, and
   after reading the artefact it is provenance-stale, not arithmetic-wrong.**
   Re-run directly: `FAIL: panel.session_field 'evidence_cutoff' != re-derived
   'base_bar'`. Read the two artefacts side by side:

   | | published face `results/etf_premium/PREMIUM-FORWARD.json` (19:16) | live ticket `TICKET-2026-12-07.json` |
   |---|---|---|
   | `ticket_session` | 2026-12-07 | 2026-12-07 (via `pp.ticket_session`) |
   | answering field | `evidence_cutoff` | `base_bar` (session=None, base_bar=2026-12-07) |

   **Same day, different field name.** The session is resolved through the shared
   fallback chain session → `base_bar` → `evidence_cutoff` → `feed_status.ticket_bar`;
   the ticket now carries `base_bar`, so the same day is now answered by a different
   key. `check()` compares the key name (`for k in ("ticket_session", "session_field",
   …)`, L927-931), so a benign provenance change reads as a defect until the writer
   re-runs. Verdict: **the chain's invoice — `run` republishes with the same numbers
   and `session_field=base_bar`.** The residual observation (not a fix this round):
   the r1609 contract is "today must be the ticket's own bar" — the day — so a name
   comparison makes a fallback chain's own behaviour look like a fault (r1850 family:
   a red that only a re-run can clear).
2. `product: CEO one-pager (bars, dates and cash constraints agree)` → **RED_SELFTEST,
   and the only real defect on the roster.**
   `python scripts/ceo_live_usage.py --selftest` ends with
   `FAIL ['the page says whether the ticket gets stopped by its own rule (r2218)',
   'a breached gate says stop on the page and never prints 不提示 (r2218)']` — the
   page-side r2218 contract is not met by the current page, and the rest of the
   87-leg selftest passes.

Only the second is a code face (`scripts/ceo_live_usage.py`); both are **named, not
touched** under this round's contention.

### Erratum (same round, 22:2x)

An earlier version of this card said of the forward leg "one of the two names is
wrong". That was wrong, and the artefacts say so: the two sides name the **same day**
(2026-12-07) and differ only in which key answered the fallback chain. Corrected in
place above; the roster count moves from "2 real defects" to **1 real defect + 1
provenance-stale invoice**. The rc=1 from both `check` / `--selftest` runs is the
finding, not an environment error: they reproduce on demand and the failing assertion
is quoted verbatim above.

## One tool-honesty finding

The classifier calls both of those `RED_STALE`. Its word list keys on `behind`, and the
`ceo_live_usage` leg's detail line contains "behind" in prose while the decisive fact
is a `selftest: FAIL [...]` list. A reader who trusts the class alone would send the
r2218 page defect to the chain to be "re-derived", and the chain would re-derive it
green-ish while the assertion still fails. `smoke_red_recheck`'s `freshly()` inherits
the same word list and returns `RED_STALE` for it too — so the misclassification is
consistent, not a one-tool bug. The honest reading is: **`STALE` from these two tools
means "the words looked stale", not "the chain will heal it"; only the leg's own check
entry can say which.**

## What this round does not claim

* Not that the tree is green: 6 reds stand, 16 are unmeasured outside a full suite.
* Not that the 21:20 smoke is current: it predates this body's session and the loop's
  22:07 chain slice.
* No face repaired, no writer invoked, no S6 leg run (`newly_dirty_paths: []` is the
  proof for the re-ask; the triage face writes only itself).

Ledger line for the round report (this body's only entry):

`2026-12-07T22:2x | r2583 dup-body | bm-c | CONTENTION rc=3 (peer pid 8656 alive, 37 shared faces written before this body started; its chain slices at 21:53/22:07) -> new files only. Product = fresh read of the 24-red roster: 1 healed since the smoke, 5 of 6 remaining reds are STALE invoices, 16 legs have no check entry (only a full run can re-ask them), and the 2 non-STALE legs are read to the artefact -- premium_forward is provenance-stale (same day 2026-12-07, answering key evidence_cutoff vs base_bar), ceo_live_usage carries the roster's only real defect (r2218 two legs). Read-only proof: smoke_red_recheck newly_dirty_paths=[]. No state bump (peer owns 2583).`
