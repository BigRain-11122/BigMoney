# QA · S6 chain slice AC + four red repairs (round 2899, 2026-12-27)

- machine: `bm-c` · round 2899 · dept 数据/工程
- evidence: `results/_s6chain_r2899a.out.txt` (gitignored), `results/_s6chain_r2899b.out.txt` (in flight at close)

## Chain slice r2899a — legs 490..507 (18 legs, 420s)

| leg | rc | note |
|---|---|---|
| 490 `import_git_coverage` | 0 | 3526 files / 25564 imports / 0 missing |
| 491 `panel_consumer_staleness` | 0 | `UNLABELED_DRIFT_OR_DEFECT:4` — 157 asked / 37 stale / 4 unlabeled, lane tail 2026-12-25 |
| 492 `bench_face_verdict_cost` | 0 | re-derives byte-for-byte |
| 493 `bench_cmdty_capacity` | 0 | re-derives |
| 494 `bench_cmdty_open_capital` | 0 | re-derives |
| 495 `bench_cmdty_impact_funding` | 0 | `UNSTABLE_ACROSS_K` |
| 496 `bench_verdict_book` | 0 | re-derives |
| 497 `work_bank_supply_truth` | 0 | supply face == fresh build |
| 498 `book_page_inputs` | **3** | STALE → repaired this round (see below) |
| 499 `etf_book_headline_phase_band` | 0 | re-derives |
| 500 `cb_dual_low_seasoning` | **3** | 身份腿不符 → classification fixed + face re-derived (below) |
| 501 `etf_book_no_trade_band` | 0 | `NO_TRADE_BAND_DOES_NOT_PAY` |
| 502 `ceo_page_answer_book` | 0 | `ceo_live_usage` regenerated (LIVE-2026-12-27) |
| 503 `etf_book_drawdown_horizon` | 0 | `FULL_PATH_DEPTH_IS_MOSTLY_TIME` |
| 504 `etf_book_recovery_wait` | 0 | `TYPICALLY_WEEKS_WITH_ONE_LONG_TAIL` |
| 505 `smoke_negcontrol_vacuity` | 0 | `PUBLISHED_CONTROLS_SPEAK` |
| 506 `divlowvol_rebalance_gap` | 0 | `DELAY_GAIN_PP` gap -0.74pp |
| 507 `divlowvol_panel_freshness` | **2** | honest external: astock panel 2026-12-11 vs source 2026-12-25 (astock_daily lane = bm-b) |

After the slice the journal reached leg **507/581** (74 legs left; 15/18 rc0 in this slice).
Next slice `r2899b` charged detached (legs 508+; at close it had reached 510/581, 3 rc0).

## Repairs landed this round

### 1. `book_page_inputs` — the rebuild wrote a different page than the reader opens

- Symptom: `STALE: LIVE-BOOK-20261227.json is older than 11 of the 65 faces it quotes`
  even after the chain paid the declared `rebuild` (40s) — the rebuild wrote
  `LIVE-BOOK-20261225.*` (the pricing day) while `docs/live_book/latest.json` points at
  `LIVE-BOOK-20261227.json` (today's page, created by `run` because the 12-25 page had never
  been written when the 12-25 bar landed).
- Fix: `scripts/etf_book_ceo_page.py` — `rebuild` now writes the page the pointer names
  (`_pointer_page_day() or _asof`), r1895's pricing-day default kept as fallback.
- Evidence: the two erroneous `LIVE-BOOK-20261225.*` files quarantined to
  `results/_quarantine/r2899_rebuild_wrong_target/` (gitignored, untracked); probe after fix
  → `OK LIVE-BOOK-20261227.json is at least as new as all 65 faces it quotes`, rc0.

### 2. `cb_dual_low_seasoning` — an identity leg that called a moved published face "CHECK FAILED"

- Symptom: check printed `身份腿不符: sharpe face=0.8305 published=0.8014` (rc3, no "STALE"
  word) although `results/cb_dual_low.json` had simply advanced from 12-11 to 12-25 — so the
  chain never paid the rebuild (r1345) and the leg stayed red.
- Fix: `scripts/cb_dual_low_seasoning.py` — when the published face's `evidence_cutoff` is
  newer than this face's, check prints `STALE` and returns 3; same-cutoff mismatch stays
  `CHECK FAILED` (r1934 both directions).
- Evidence: re-ran `run` (44.8s) → face at cutoff 2026-12-25,
  `verdict=SEASONING_NEITHER_HELPS_NOR_HURTS best=excl_lt_60 +0.18pp`,
  `check` rc0, `selftest 15/15`. Smoke leg "cb_dual_low_seasoning (verdict is on the panel's
  own bar)" condition now holds (check rc0).

### 3. Staggered book's next turn beyond the published calendar (r2818 cliff)

- Symptom (2 smoke legs red): `next_turn` absent from the registry's staggered row and
  `next_actions[].due_date_estimate` both null, because the official calendar ends
  2026-12-31 while the sleeves turn at positions 5314/5319 (~2027-01).
- Fix: `scripts/etf_paper_signal.py` — new `due_beyond_calendar()` names WHICH None it is
  (project_due_date still refuses to invent a date, selftest leg kept); `next_actions` carry
  `due_beyond_calendar` + `calendar_last`. `scripts/etf_book_registry.py` carries
  `anchor="beyond_calendar"` (with due_pos / calendar_last) in `next_turn` and renders
  `leg0@beyond calendar 2026-12-31 (pos 5314)`. `smoke_test.py` — both legs accept
  beyond-calendar as an answer (a date, or the calendar edge named).
- Evidence: `etf_paper_signal --selftest 12/12`; `etf_book_registry selftest 39/39`;
  ledger row as_of 2026-12-25 rebuilt with the two fields; registry rebuilt
  (`next_turn` has both legs, `anchor=beyond_calendar`).

### 4. Lane-ownership declaration for 2026-12-27

- `scripts/lane_ownership_declaration.py run` → `docs/lane_ownership/DECLARATION-2026-12-27.md`
  + `DECLARATION-latest.json`; the freshness face had moved to 2026-12-27T14:13:32 (its
  leg ran earlier in the chain), and the smoke leg "the row the 11-08 enable decision reads
  agrees with the declaration" only needed the day's own document to exist (who_named was the
  single False in its detail).

## Guards (same round)

- `pool_dualrun_reconcile run` → ZERO-DRIFT (751 entries, streak 51, cutoff 2026-12-11T10:45)
- `compute_audit.py` → rc0, `FLAG:pool_starvation,supply_floor` (calendar, named)
- `py_watermark.py probe` → rc0, `insufficient_history` (n=2, local_batch_running=true)
- `attrition_ledger_guard.py scan` → CLEAN (4 ledgers)
- `orders_ack_scan.py` → CLEAN (119 orders / 380 acks / unacked=[])
- group `decisions.md` 256,527B sha16 `1915b1bb5e78460c` == watermark; `orders.md`
  132,944B sha16 `c6db87dd324b78d9` == watermark → zero new rows
- `smoke_reuse_probe` at open: SMOKE_FINISHED 967 legs / 896 pass / 70 fail / 1 unverified
  @15:30:21 (adopted per r2412); suite not re-run this round (chain still in flight)

## Left open (honest)

- 74 chain legs remain (508..581; legs 543-576 hold most of the STALE smoke reds, 577-581 the
  page legs) — next slice `r2899b` in flight.
- `divlowvol_panel_freshness` rc2 (astock panel 12-11 vs source 12-25, bm-b lane).
- Full smoke not re-run after this round's fixes (needs the chain to finish first).
