# QA · probe timeout kills the process tree r2867 (2026-12-20)

- machine: `bm-c` · round 2867 · dept 工程/研究
- files: `scripts/chain_contract_word_audit.py` · `qa/probe-timeout-tree-kill-r2867.md`
- live face: `results/_checkonly_audit_progress.json` · `results/_checkonly_sweep_r2867.out.txt`

## What happened (r2865b sweep, started 17:19:09 by round 2865)

- sweep `chain_contract_checkonly_audit.py run --budget-sec 1500` (pid 28120, launcher pid 2404)
  stopped writing progress at **17:36:48** (126/262, last leg `capital_placement`).
- next leg row 127 = `etf_book_phase_atlas_write` → `python scripts/etf_book_phase_atlas.py refresh`,
  which fans out into a **ProcessPoolExecutor (24 workers)**.
- `wa.probe()` used `subprocess.run(..., timeout=timeout)`. On timeout it kills **only the direct
  child** (`taskkill` not used), then calls `communicate()` again waiting for the stdout pipe to
  close. The 24 ProcessPool workers (parent pid 27804, dead at ~17:38:48) still held the pipe open,
  so the sweep blocked **forever** — 15+ minutes past its own 1500s budget, with 24 idle workers
  holding ~3.4 GB RAM (age 13.3 min, cpu delta 0.0).
- `orphan_face_probe` flagged the launcher pid 2404 as the single orphan (its parent shell dead);
  the 24 workers did not meet the probe's third condition (cpu-stalled flag), so they were not
  named.

## Fix

`scripts/chain_contract_word_audit.py`:
- `probe()` now uses `subprocess.Popen` + `communicate(timeout=...)`; on `TimeoutExpired` it calls
  `_kill_tree(proc)` before draining/returning.
- `_kill_tree()`: on Windows `taskkill /F /T /PID <pid>` (whole tree), then `proc.kill()`; on POSIX
  `os.killpg(os.getpgid(pid), SIGKILL)` with `start_new_session=True`.
- after tree kill, `communicate(timeout=5)` + `wait(timeout=5)` are bounded; pipes are closed and
  the leg returns `rc=124`, `"TIMEOUT after %ds"` exactly as before.
- new selftest leg **l14** (`a timed-out probe kills the tree holding its pipe`):
  a child spawns a grandchild that inherits stdout and both sleep 60s; `probe(timeout=1.0)` must
  return rc=124 in <20s; a normal command still returns its own rc and first line.
  selftest **16/16 PASS** (was 15/15). `chain_contract_checkonly_audit.py --selftest` **29/29 PASS** rc0.

## Live re-cert

| step | evidence |
|---|---|
| stuck pool killed | 26 pids: launcher 2404 + sweep 28120 + 24 `multiprocessing.spawn` workers (ppid 27804, dead); `alive_after=[]` |
| orphan probe after | `orphans=0` (py_faces 4, resident_servers 2 — drama_workbench_server/ComfyUI exempt) |
| new sweep | `pythonw Tools/run_checkonly_sweep_detached.py results/_checkonly_sweep_r2867.out.txt 1200`, pid 15748, started 17:59:31 |
| row 127 no longer hangs | `PROGRESS 127/262 etf_book_phase_atlas_write UNPROBED_TIMEOUT` at **121.1s**, then sweep continued rows 128–134 |
| progress | 126/262 (17:36:48) → **140/262 (18:05:25)** and still advancing at close (rows 128–140 all CURRENT) |

## New red found by the sweep (row 130)

- `etf_book_premium_leak_write` → `UNEXPLAINED_RED` rc3, 0.1s, first line `[run] NO_IOPV_SNAPSHOT`.
- Check command: `python scripts/etf_book_premium_leak.py run`; it needs
  `data/etf_premium/snap/<session>.csv`; snapshots on disk stop at **2026-12-11**
  (`results/etf_premium/_fetch_gate.json`: `last_ok_session=2026-12-11`, source `sina.nav_not_iopv`).
- This is a supply gap, not a script defect — next pointer (not fixed this round).

## Guards (same round)

- `python scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT (751 entries, streak 51, cutoff 2026-12-11T10:45:00+08:00) rc0
- `python scripts/attrition_ledger_guard.py scan` → CLEAN (4 ledgers, historical shrinks healed) rc0
- `python scripts/py_watermark.py probe` → rc0 `loaded_ok` (cpu 82%, py 100%, local_batch_running=true, 34 py procs = sweep + pool)
- `python Tools/orphan_face_probe.py` → orphans=0
- `python Tools/repo_write_contention.py --lookback-min 45` → CLEAN rc0 (single host pid 5644)
- `python Tools/smoke_reuse_probe.py` → SMOKE_FINISHED 965/965 (2026-12-13T14:09:13), adopted not re-run
- `python Tools/orders_ack_scan.py` (round-start log) → CLEAN (119 orders / 380 acks / unacked=[])
- group tree `K:\Fluxgroup\FluxGroup` `origin/main` has no `docs/decisions.md` → zero new decision rows

## In flight at close

- sweep r2867 pid 15748 (budget 1200s → ~18:19:31) resumes from 126/262 and will write
  `results/chain_contract_checkonly_audit.json` when its budget ends; face not in this commit.
- no S6 chain resume this round (sweep in flight); no planned tasks touched.

## Next

1. Next round: pick up the r2867 sweep output (progress 134+/262) and commit the refreshed
   `results/chain_contract_checkonly_audit.json`.
2. Investigate `etf_book_premium_leak_write` `NO_IOPV_SNAPSHOT` (IOPV snapshots stop at 12-11) —
   either restore the snapshot lane or classify as a named source block.
3. Keep the 2 known reds named: `lane_source_truth` SOURCE_BLOCKED, `etf_book_premium_leak_write` UNEXPLAINED_RED.
