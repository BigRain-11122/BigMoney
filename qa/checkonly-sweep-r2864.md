# QA · checkonly sweep continuation r2864 (2026-12-20)

- machine: `bm-c` · round 2864 · dept 工程/研究
- runner: `pythonw Tools/run_checkonly_sweep_detached.py results/_checkonly_sweep_r2864.out.txt 900`
  (child pid 24460; 14:19:36→14:34:37; elapsed 900.2s; EXIT 3)
- command: `python scripts/chain_contract_checkonly_audit.py run --budget-sec 900` (resumes `results/_checkonly_audit_progress.json`)

## Before → After

| field | before (r2863) | after (r2864) |
|---|---|---|
| n_probed | 81 / 262 | **94 / 262** (+13) |
| n_red | 2 | 2 (unchanged) |
| n_unprobed_timeout | 3 | **2** |
| verdict | INCOMPLETE_SWEEP | INCOMPLETE_SWEEP |
| `--check` | rc1 STALE | rc1 STALE (94 of 262 probed) |

## Three old timeouts → CURRENT (ladder retry, budget 240s, attempts=1)

- `event_exec_gate`: CURRENT rc0 191.2s
- `etf_book_spanning`: CURRENT rc0 65.6s
- `etf_sign_enum`: CURRENT rc0 61.3s

## New rows probed (rows 82..94)

- CURRENT: `etf_sign_stability` (62.9s), `etf_lowvol_book` (37.4s), `etf_sign_pit_combo` (118.7s), `etf_book_block_write` (0.9s), `etf_book_production` (50.9s), `etf_book_causal_headline` (48.9s), `etf_book_causal_rebuild` (0.9s), `etf_book_overnight_gap` (0.9s), `etf_book_open_slicing` (0.9s), `etf_book_exit_liquidity` (47.6s), `etf_book_forced_hold` (64.8s) — 11 rows
- UNPROBED_TIMEOUT: `etf_sign_cells` (120.1s), `etf_book_min_capital` (27.0s) — 2 rows

## Remaining red (unchanged, not new defects)

- `lane_source_truth`: SOURCE_BLOCKED rc3 — `astock_daily PASS panel_tail=2026-12-18 expected=2026-12-18 files=40/5221 log_fail=0/0`
- `etf_book_forward`: SILENT_FREEZE rc3 — `RESTATED 2026-12-11 nav 0.9954523750 -> 0.9954508682 (factor 0.9999984863, 5 later row(s) rescaled CHAIN BROKEN on 5 bar(s))`

## Guards (same round)

- `python scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT (751 entries, streak 51, cutoff 2026-12-11T10:45:00+08:00) rc0
- `python scripts/compute_audit.py` → rc0, FLAG `pool_starvation,supply_floor` (calendar: 4 candidates refused/undecidable, named)
- `python scripts/py_watermark.py probe` → rc0, `insufficient_history` (local_batch_running: astock_daily refresh lock)
- `python scripts/attrition_ledger_guard.py scan` → CLEAN (4 ledgers)
- `python Tools/s6_chain_bmc.py --selftest` → 20/20 PASS
- `python Tools/orders_ack_scan.py` → CLEAN (119 orders / 380 acks / unacked=[])

## In flight at close

- S6 chain resume slice detached: `pythonw Tools/run_chain_detached.py results/_s6chain_r2864.out.txt 2859 60 600`
  started 14:35:51, pid 28136; leg 144 `face_orphan_census.py run` in flight from 14:36:29; journal round 2859 unchanged (139/581 done, 6 resident_red).
- `update_astock_daily.py refresh` pid 9568 (started 13:59:34) still running; orphan_face_probe orphans=0 (not killed).

## Next

1. Continue sweep from 94/262 (remaining 168; it will retry the 2 new timeouts first).
2. Do NOT edit `Tools/s6_chain_bmc.py` LEGS while the 94-row sweep cache is useful: changing the leg table changes `chain_sha256` and invalidates the sweep. Wire `phase_k_curve` / `phase_pairing` after the sweep completes.
