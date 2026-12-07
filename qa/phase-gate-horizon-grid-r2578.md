# QA — r2578 ETF book phase-gate horizon grid

Face: `scripts/etf_book_phase_gate_horizon_grid.py`
Receipt: `results/etf_book_phase_gate_horizon_grid.json`
Doc: `research/ETF-BOOK-PHASE-GATE-HORIZON-GRID.md`
Round: r2578 (bm-c, 2026-12-07) · cutoff 2026-12-04

## Charter checklist

| item | status | evidence |
|---|---|---|
| Selftest, every rule has a leg | PASS | `selftest` 14/14 rc0 — L1-L4 the four frozen words, L5-L6 boundary/evaluability, L7 grid shape, L8 the truncation identity, L9a/L9b gate re-derivation and its sensitivity, L10 h=4-only composition axis, L11 bind tally, L12 full-years diagnostic cannot upgrade a state, L13 empty book is not a pass |
| Negative controls | PASS | L9b (change one year → verdict changes), L12 (a full-years-only ADMIT cannot lift a REFUSE state), L13 (empty ≠ ADMIT_SURVIVES_THE_YEARS) |
| Run completes, rc0 | PASS | 42 entries × 3 arms = 270 cells, 122.7s, `run rc0` |
| Check re-derives without the engine | PASS | `check rc0 CHECK OK books=3 entries=42 cutoff=2026-12-04`; 270/270 cell verdicts re-derived from stored yearly returns via `candidate_year_gate.admission_block`; per-book state re-derived from cells; every cell asserted to end on 1 January; every evaluable entry asserted to carry an h=4 row |
| No retyped arithmetic | PASS | engine `candidate_year_gate_phases.arm` → `etf_robust_pf.open_to_open_equity`; aggregation `etf_book_year_gate.yearly_returns`; gate `candidate_year_gate.admission_block`; line `G.TOP2_SHARE_MAX` — all imported |
| Frozen rule before read | PASS | `rule` block written into the receipt by `run`, fingerprints in doc; the two ruler defects (top2 > 1.0 on negative years, 2/n floor) are printed as observations, not fixed |
| evidence_cutoff present and matching the panel | PASS | `evidence_cutoff = 2026-12-04 = data.last_bar`, asserted by `check` |
| Read-only over shared faces | PASS | writes only its own receipt; engine imported; no shared JSON touched (round was `CONTENTION rc=3`) |
| Honest NOT-done list | PASS | doc §"Not done": no gate change, no adoption, no S6 leg, no smoke leg, no p-value |

## Numbers quoted in the doc (spot-checked against the receipt)

- h=4 admits 8/42 (adopted), 2/42 (base), 5/42 (floor_050); all in 2020 entries.
- bind counts h=4: Y4_top2_share ×34 / ×40 (+Y3_worst_year ×1) / ×37.
- flips with horizon only: h4→h5 2/30, 7/30, 5/30; h5→h6 8/18, 8/18, 4/18.
- `nobond_base` 2020-01-01: top-2 0.8237 → 0.6967 → 0.7236 (CONDITIONAL → ADMIT → CONDITIONAL)
  with the 2020-2023 returns unchanged at +25.99 / +9.52 / +2.33 / +5.27.
- 6 of 270 cells carry top-2 share > 1.0 (signed-sum denominator).

## Not run this round

- Full smoke suite (~950s) — not launched, so no red-count claim; the last finished run
  (r2577, 877 legs / 876 pass) was consumed at round start and its single red
  (`etf_book_brake_sensitivity`) was already healed by r2577's own refresh.
- S6 chain legs — `CONTENTION rc=3` at round start (2 hosts alive), so no shared writer
  face was touched.
