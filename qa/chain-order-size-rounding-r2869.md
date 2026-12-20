# QA · chain leg order + live_size rounding ruler r2869 (2026-12-20)

- machine: `bm-c` · round 2869 · dept 工程/研究
- files: `Tools/s6_chain_bmc.py` · `scripts/etf_book_live_size_provenance.py` ·
  `results/etf_book_live_size_provenance/SIZE-PROVENANCE.json` ·
  `results/etf_book_half_year_provenance.json` · `qa/chain-order-size-rounding-r2869.md`

## What was red / owed (carried from r2868)

1. `etf_nav_source_dating` sat AFTER `premium_choice` in the chain despite the r2668 comment
   saying the producer moved first — so `premium_choice` read yesterday's dating face inside
   the same pass (writer-after-reader).
2. `live_size_provenance --check` failed 11/12: `verdict re-derived by compare() from the
   published inputs` (rc1). Published `gap_pp=-21.41`, re-derive from published
   `k_beta=0.457321 / k_vol=0.671471` gave `-21.42`.
3. `half_year_provenance_write` was UNEXPLAINED_RED (rc3 REFUSED: calibers did not reproduce
   the published phase receipt); `etf_premium_universe_audit` check was red in the sweep.

## Fix 1 — chain order (r2668 finally landed)

- Moved the `etf_nav_source_dating` leg block (comment + tuple) from line 2923 to immediately
  before `premium_choice_write` in `Tools/s6_chain_bmc.py`.
- `--selftest`: **20/20 PASS**.
- Live run: `python Tools/s6_chain_bmc.py 2869 --only=etf_nav_source_dating,premium_choice_write,premium_choice`
  → all 3 rc0 in that order:
  `CHECK_OK rows=1682 ... ticket_legs=5` → `SAME_INPUTS ... face left untouched` → `ok: true
  NO_STRETCHED_LEG`.

## Fix 2 — live_size_provenance gap printed at its own precision

- Root cause: `compare()` returned `k_beta/k_vol` rounded to 6dp but computed `gap_pp` from
  the unrounded floats; the receipt was not re-derivable from its own printed inputs
  (0.01pp double-rounding artifact; r2708's "reproduce at published precision" law).
- `compare()` now rounds `kb=round(k_beta,6)`, `kv=round(k_vol,6)` first, then
  `gap = kb - kv`, and returns those exact values.
- New selftest leg L10b pins the rule; `--selftest` **29/29 PASS**.
- Writer re-run: `run` 41.5s → `k_beta=0.457321 k_vol=0.671471 gap_pp=-21.42`;
  `--check` **12/12 rc0**.

## Fix 3 — reds re-probed on the live tree

- `half_year_provenance` re-run rc0 in 46.5s (`identity cells=15 dev_top2=0.0 ok`), wrote face.
- `weight_provenance refresh` rc0 in 38.2s (sweep's 37s timeout was budget starvation at row 230).
- `etf_premium_universe_audit check` → `CHECK OK sessions=25 latest=2026-12-18 ...`.
- `lane_source_truth` remains `SOURCE_BLOCKED` on the moneyflow upstream (panel tail 2026-11-20
  vs expected 2026-12-18; 31/40 log lines source-failure) — not this lane.
- `t35_open_fill_verify` remains `NO_EVIDENCE` for 2026-12-18 (marks lane gap, host down).

## Verification

- `py_compile` rc0 for both scripts; chain selftest 20/20; live_size selftest 29/29; check 12/12.
- `pool_dualrun_reconcile run` → ZERO-DRIFT 751 entries, streak 51.
- `attrition_ledger_guard scan` → CLEAN 4 ledgers.
- Detached sweep restarted under the new chain sha: `results/_checkonly_sweep_r2869b.out.txt`
  (worker pid 9868 in lock, 900s budget, no second sweep).
