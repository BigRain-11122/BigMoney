# r2548 — elected ruler read across the phase set

**What was built**: `scripts/etf_book_elected_ruler_phases.py` → `results/etf_book_elected_ruler_phases.json` →
`research/ETF_BOOK_ELECTED_RULER_PHASES.md`; new S6 leg `etf_book_elected_ruler_phases`.

## Completion checks

| check | result |
|---|---|
| offline selftest | 15/15 PASS |
| `run` | rc0, face + doc written |
| `check` (re-derive vs published) | rc0 `CHECK OK books=4 headline=REFUSAL_SURVIVES_ON_EVERY_PHASE cutoff=2026-12-04` |
| S6 leg `--only=etf_book_elected_ruler_phases` | rc0 0.8s |
| chain selftest after the leg was added | 20/20 PASS |
| `evidence_cutoff` at face top level | present (2026-12-04, read from the phase-gate data block) |

## What makes the reading trustworthy

- **imported, not retyped**: the elected ruler comes from `etf_book_admission_ruler_election.elect()`; the line
  from `etf_book_year_caliber.CALIBERS`. Editing a line in one place moves this face with it.
- **two negative controls**: L8 a flat seven-year book passes both rulers (they agree), L9 a book with
  half-life 2 but breadth 6.6 splits the two rulers — so a hidden constant would fail L9.
- **no repricing**: every value is read from two published receipts (`etf_book_phase_gate.json`,
  `YEAR-GATE.json`); the face cannot create a number the chain did not already publish.
- **the printed reason is a labelled contrast column only** (L14): no verdict is computed from `net_top2_share`.
- **`not_a_verdict: true`** and no line/admission/production file is written.

## Known limits (printed on the face, not hidden)

- five weekly starts re-bucket the same bars; agreement is not five draws.
- a degenerate phase (|net|/gross ≤ 0.50) prints 1 for the same reason a one-year book does; every phase of these
  three books is in 0.60–1.00, so no reading here is that artefact (printed per phase).
- wiring the elected word into the calendar receipt is an admission-rule change → adoption round, not this face.
