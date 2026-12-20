# QA · forward ledger restatement rescale r2865 (2026-12-20)

- machine: `bm-c` · round 2865 · dept 工程/研究
- product: `scripts/etf_book_forward.py` fix + `results/etf_book_forward/LEDGER.json` healed (`live`) + `results/etf_book_forward_settle_audit.json` refreshed
- note: `research/ETF_BOOK_FORWARD_RESTATE.md`

## Defect (found as the checkonly red `etf_book_forward` = SILENT_FREEZE rc3)

`restate_provisional` scaled **every** later row by the restatement factor
(`factor = nav_settled / nav_published`). A row that was appended *after* the panel settled
already re-derives on the settled chain — scaling it moves a correct mark off the panel,
and the chain gate then measures that drift itself.

2026-12-20 14:00:34 (before fix):

| field | value |
|---|---|
| ledger status | **frozen** |
| restated bar | 2026-12-11 `0.9954523750 -> 0.9954508682` (factor 0.9999984863) |
| later_rows_rescaled | **5** |
| chain_intact | **false** — 5 chain breaks (12-14..12-18) |
| drift settled_faces | 12-14 `1.512e-06`, 12-15 `1.513e-06`, 12-16 `1.504e-06`, 12-17 `1.499e-06` |
| settle audit | `drift_on_settled_bar` |
| checkonly leg `etf_book_forward` | SILENT_FREEZE rc3 (56.5s) |

Example break: 12-14 expected_from_panel `0.9990888976` vs ledger_after_rescale `0.9990873853`
(= expected × factor). The freshly derived value did not move when 12-11 was restated; the
rescale was the only thing that moved it.

## Fix

Per-row decision taken from the fresh map (the same map the chain check already gets):

- if `abs(fresh[bar].nav - row.nav) <= gate` → the row is already on the settled
  derivation → **kept** (counted in `later_rows_kept`), not scaled;
- otherwise → scaled by the factor as before (a row that really rode the provisional bar);
- the existing chain check still measures every later row against the panel and names
  breaks (`chain_intact` / `chain_breaks` unchanged).

`gate = DRIFT_TOL + 1e-10*(j-i) + 1e-12` (same gate the chain check uses).

## Selftest

`python scripts/etf_book_forward.py --selftest` → **SELFTEST OK, 116 PASS** (was 114; +2 legs):

- `r2865: a later row already on the settled derivation is kept, not rescaled`
  (later_rows_rescaled 0, later_rows_kept 2, chain_intact true)
- `r2865: the two cases are decided per row (one rescaled, one kept)`
  (rescaled 1, kept 1, chain_intact true)

Existing legs still pass: mid-chain rescale moves the tail and chain intact; a chain that
does not match the panel is reported broken; withdrawn row never scaled.

## Heal (no --rebase, no history rewrite)

`results/etf_book_forward/LEDGER.json` was restored to HEAD (last published state: 36 bars,
last 2026-12-11, status live — the 13:49/14:00 runs were uncommitted), then re-run with the
fixed code:

| run | ts | result |
|---|---|---|
| 1 | 2026-12-20T17:02:56+0800 | APPENDED 5 bars → 2026-12-18 (`new_bars=5`) |
| 2 | 2026-12-20T17:04:14+0800 | RESTATED 2026-12-11 `0.9954523750 -> 0.9954508682` (factor 0.9999984863, **0 later row(s) rescaled, chain intact over 5 bar(s)**) |

After (ledger):

| field | value |
|---|---|
| status | **live** |
| last bar | 2026-12-18 nav `0.9946382436` dd −2.11% cash 15.7% (provisional) |
| 12-14..12-17 | `0.9990888976` / `0.9998736598` / `0.9933493095` / `0.9901948523` (settled) |
| restatement 12-11 | later_rows_rescaled **0**, later_rows_kept **5**, chain_checked 5, chain_intact **true** |
| drift | faces `[]`, max_abs `1.0e-10` |
| 12-11 row | nav `0.9954508682`, nav_published `0.9954523750`, later_rows_kept 5 |

## Verification

- `python scripts/etf_book_forward.py` (the checkonly leg's own command) → **rc0** (was rc3)
- `python scripts/etf_book_forward_settle_audit.py run` → `VERDICT no_drift | ledger live | ledger re-derives clean` (was `drift_on_settled_bar`)
- `python scripts/etf_book_forward_settle_audit.py check` → `CHECK: stored=no_drift fresh=no_drift MATCH` rc0
- `python scripts/etf_book_forward.py --selftest` → SELFTEST OK 116 PASS
- guards: `attrition_ledger_guard scan` CLEAN (4 ledgers) · `pool_dualrun_reconcile run` ZERO-DRIFT (751 entries, streak 51) · `compute_audit` rc0 `FLAG:pool_starvation,supply_floor` (calendar, known) · `py_watermark probe` rc0 `insufficient_history`

## Not done / honest notes

- 19 historical restatements (2026-11-12..2026-12-10) still carry `CHAIN BROKEN` from the
  same old rescale in the record; they are history and were left verbatim. Current bars
  re-derive clean (drift faces empty); the settle audit reads
  `restatement_left_a_broken_chain` for the record while its verdict is `no_drift`.
- The checkonly leg row for `etf_book_forward` (index 71) still holds the old cached
  SILENT_FREEZE reading with the old script digest; the running sweep will re-probe it
  (digest changed) on its next pass — until then `chain_contract_checkonly_audit --check`
  reports the digest move as STALE (expected).
- Sweep in flight: `pythonw Tools/run_checkonly_sweep_detached.py results/_checkonly_sweep_r2865.out.txt 1500`
  started 16:49:45 (pid 13644); 94 → 109+ probed during this round.
- No `--rebase` used; no engine/exit_rules composite touched; no scheduled task touched.
