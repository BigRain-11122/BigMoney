# QA — silent-stale witness r2849 (bm-c)

Face: `results/chain_silent_stale_witness.json` · Script: `scripts/chain_silent_stale_witness.py`
Panel bar: **2026-12-11** (weekend; last settled bar) · Triage input: `results/chain_contract_candidate_triage.json`
sha256 a4a7c9ed9d04…

## What was measured

r2848 triaged 29 chain legs that can never print the word the chain pays on. That is a
shape verdict. This round prices the lag: each candidate's declared cutoff vs the daily
panel's own bar sequence (not calendar days), and — new this round — whether each reader
reads the face as a current number or cites it as history.

Result over the 29 candidates: **n_stale = 20**, max lag 52 trading days.

| verdict | n | meaning |
|---|---|---|
| LAGGING_WITH_LIVE_READER | **7** | lagging ≥1 bar and at least one reader names it with no history marker |
| NO_CUTOFF_FIELD | 2 | face declares no cutoff at all — "how stale" is unanswerable |
| CURRENT_BUT_UNGUARDED | 6 | on the last bar, but the missing STALE branch will bite on the next advance |
| LAGGING_REFERENCED_AS_HISTORY | 1 | lagging by design — its reader calls it history |
| STALE_UNREAD | 12 | lagging, no reader — repair is demotion, not a stale branch |
| CURRENT_UNREAD | 1 | current, no reader |

## The 7 harm candidates (lag, readers)

- `etf_book_seat_mde` — lag **7**, 4/4 live readers incl. `scripts/etf_book_ceo_page.py`
- `etf_book_class_weight_by_width` — lag 5, 1/1
- `etf_book_commodity_floor_attribution` — lag 5, 1/1
- `etf_book_resid_repair` — lag 5, 1/1
- `etf_book_width_vol_tradeoff` — lag 5, 3/3
- `etf_book_capacity_ruler_matrix` — lag 3, 1/1
- `etf_book_capacity_production_fills` — lag 3, 1/1

Plus two faces read with **no cutoff field at all**: `sibling_entry` (5 live readers),
`etf_book_width_neighbors` (CEO page reader).

## Self-caught correction (why the first run was wrong)

The first run labelled 8 legs `STALE_SERVED_SILENTLY`, including `etf_book_voltarget_phase`
at 32 trading days. Reading its one reader (`scripts/etf_book_vol_window_phase.py`) showed
the constant `OLDER_JSON` and the phrase "The older face on this axis" — a **historical
anchor**, not a live input. A static reader list counts mentions, not consumption. The
script now classifies each reader by the context of its naming line and that row is
`LAGGING_REFERENCED_AS_HISTORY` (not a defect). Had this not been caught, the round would
have reported a 32-day bug that does not exist.

## Limits (stated on the face)

- Lag ≠ defect. Whether a face *should* advance is a spec question (`spec_says_frozen: unknown`).
- A "live read" means the naming line carries no history marker — not that the reader
  claims the number is current. Confirming harm needs a per-reader read of the claim.
- Only top-level cutoff keys are read; a nested cutoff belongs to a sub-panel.
- The panel's bar sequence is the calendar; no other panel or clock is consulted.

## Verification

- `--selftest` **23/23** rc0 (lag-vs-calendar, date normalization, missing face, the five
  verdict states, three reader-context legs, sort order, top-level-only cutoff, unreadable
  face, check contract missing/fresh/moved, unknown subcommand rc2, body determinism).
- `run --force` rc0 → 29 rows / n_stale 20 / n_harm 7 / max_lag 52.
- `check` rc0 CHECK_OK (triage digest + panel bar both match).
- Body has no wall clock: two consecutive builds are byte-identical (L15).

## Next (≤48h)

1. Repair `etf_book_seat_mde`'s check first — it is the only harm candidate whose reader is
   the CEO page.
2. Give `sibling_entry` and `etf_book_width_neighbors` a cutoff field before any stale
   branch can even be written (r1934: no cutoff = unanswerable).
3. Defer the 12 STALE_UNREAD legs to demotion, not to check surgery.

Advisory only: this face does not modify any leg, check or shared face.
