# QA · premium leak names the denominator + 12-18 IOPV snapshot restored r2868 (2026-12-20)

- machine: `bm-c` · round 2868 · dept 工程/研究
- files: `scripts/etf_book_premium_leak.py` · `data/etf_premium/snap/2026-12-18.csv` (+ `.navok.json`) ·
  `results/etf_premium/PREMIUM-2026-12-18.{json,md}` · `results/etf_premium/_fetch_gate.json` ·
  `results/etf_premium/PREMIUM-PERCENTILE.json` · `results/etf_premium/premium_history.csv` ·
  `results/etf_premium/PREMIUM-SESSION-DELTA.{json,md}` · `results/etf_premium_universe_audit.json` ·
  `results/etf_book_premium_leak.json` · `qa/premium-leak-entry-ruler-r2868.md`

## What was red

- r2867 sweep row 130: `etf_book_premium_leak_write` → `UNEXPLAINED_RED` rc3
  `[run] NO_IOPV_SNAPSHOT`. The newest ticket is `TICKET-2026-12-18.json`
  (priced bar 2026-12-18) while `data/etf_premium/snap/` stopped at `2026-12-11.csv`.
- Root cause: the `etf_premium` chain leg (position after the sweep's reach) had not run for
  the 12-18 session; the board is a realtime print whose holes do not heal, and 12-18 was the
  last session before the weekend.

## Fix 1 — capture the missing session (explicit session re-capture path)

`python scripts/etf_premium_face.py fetch --session 2026-12-18` (the r1604 deliberate re-capture
path; the normal `fetch` gate refuses on a non-trading day 2026-12-20):

- EM board failed on this host (RemoteDisconnected / 502 across push2 hosts) → sina fallback;
- `fallback board: sina prices 1669/1670, NAVs 1561/1670, session 2026-12-18`;
- wrote `data/etf_premium/snap/2026-12-18.csv` (1669 rows) + `2026-12-18.navok.json`;
- `results/etf_premium/PREMIUM-2026-12-18.{json,md}` — the face itself names the reader:
  `sina_nav_not_iopv`, `denominator: the session's published unit NAV, NOT an intraday IOPV`.

## Fix 2 — the consumer now names the denominator it prices against (r2868)

The snapshot's `source` column is `sina_nav_not_iopv` (published unit NAV), not `em_iopv`.
`etf_book_premium_leak.py` was still calling price/denominator − 1 "above IOPV" and its
`rulers.entry` said `price / IOPV - 1` — the two rulers its own contract keeps apart
would be blended on every fallback session (the 12-11 snapshot was also `sina_nav_not_iopv`).

Code in `scripts/etf_book_premium_leak.py`:

- new `entry_ruler_of(iopv)` → `{snapshot_sources, denominator, label}`:
  `intraday_iopv` (em_iopv only) / `published_unit_nav` (sina fallback) / `unknown_reader`
  (no source column) / `mixed_or_other_reader`;
- `build()` emits `entry_reader`, sets `rulers.entry` from the reader label, and
  `_reason_ruler()` rewrites "above IOPV" to "above the session's published unit NAV
  (sina fallback, not intraday IOPV)" on fallback faces;
- `check()` refuses a face whose `entry_reader` is missing or does not match the snapshot's
  own `source` column (reads `data/etf_premium/snap/<iopv_session>.csv`);
- `gather()` prints `[ruler] entry denominator=... sources=...`;
- selftest +6 legs **55/55 PASS** (was 49/49).

## Live readings (2026-12-18 ticket, face re-run)

- ticket `TICKET-2026-12-18.json`, session match true, 5/5 names verified;
- `verdict=ENTRY_PREMIUM_SMALL` premium **CNY 638.12 = 0.16% of the order / 0.06% of NAV**;
- per name: 512040 +0.11% (CNY 84.76), 159209 +0.25% (CNY 199.26), 510100 +0.13% (CNY 103.60),
  159207 +0.19% (CNY 148.58), 159758 +0.13% (CNY 101.92) — all against the session's unit NAV;
- `[ruler] entry denominator=published_unit_nav sources=sina_nav_not_iopv`;
- own-history ruler unchanged: `NO_NAME_ABOVE_OWN_TOP_DECILE`, 1/5 readable (512040),
  reversion-to-own-median −CNY 127.

## Chain legs (premium family, round 2868)

`python Tools\s6_chain_bmc.py --round 2868 --only=etf_premium,etf_premium_universe_audit_write,etf_book_premium_leak_write,premium_leak,premium_percentile_write,premium_session_delta_write,premium_session_delta`

| leg | rc | reading |
|---|---|---|
| premium_percentile_write | 0 | `--no-fetch run` 1.4s |
| etf_premium | 0 | `fetch: no-op -- not a trading session (2026-12-20)` |
| etf_premium_universe_audit_write | 0 | wrote `results/etf_premium_universe_audit.json` |
| etf_book_premium_leak_write | 0 | verdict ENTRY_PREMIUM_SMALL CNY 638.12 |
| premium_leak | 0 | `CHECK_OK ... premium=CNY 638.12 (0.16% of the order)` |
| premium_session_delta_write | 0 | sessions 12-11,12-18 `PREMIUM_FLAT total_delta=363.40` |
| premium_session_delta | 0 | `CHECK_OK rows=4 ... excluded=0/0` |

## Verification

- `python -m py_compile scripts\etf_book_premium_leak.py` rc0
- `python scripts\etf_book_premium_leak.py selftest` → **55/55 PASS** rc0
- `python scripts\etf_book_premium_leak.py run` rc0 → rc; `check` → `CHECK_OK` rc0

## Downstream heal (same round)

The 12-18 snapshot moved the premium block's downstream faces off their 12-11 stamp:

- `etf_premium_universe_audit` check: first read `STALE_UNPAYABLE` (snapshots 24→25); after the
  chain writer ran, `python scripts\etf_premium_universe_audit.py check` → rc0
  `CHECK OK sessions=25 latest=2026-12-18 n=1669 max=1670 decay=1 verdict=UNIVERSE_SHRANK_WITHOUT_TRADING`
  (the sweep caught it mid-write — r2867 sweep row 201; self-heals).
- `etf_nav_source_dating` chain leg: `+refresh(rc=0, 21.2s)` → `CHECK_OK rows=1682 decidable=488
  board_same=456 board_prev=8 sina_prev=22 gap_set_rows=53 ticket_legs=5` (`results/etf_nav/source_dating.json`).
- `premium_choice`: was `STALE_UNPAYABLE rc2` ("STALE nav evidence is other session
  (source_dating.json)") because the dating producer sits **after** its reader in the chain table
  (line 2923 vs 2901 despite the r2668 comment); after the dating refresh,
  `etf_book_premium_choice.py --if-stale` → `INPUTS_CHANGED key=b81828c4efa5db3d -- rebuilding`,
  as_of 2026-12-18, verdict `NO_STRETCHED_LEG`; `--check` → `{"ok": true, "problems": [], ...}` rc0.
  (Ordering note for next round: the r2668 "producer first" comment says dating moved above
  premium_choice but the leg is still below it in `Tools/s6_chain_bmc.py`.)

## r2867 sweep close (landed 18:19:31)

`results/chain_contract_checkonly_audit.json` refreshed by the sweep started last round:
`INCOMPLETE_SWEEP`, `n_probed=216/262`, `n_red=8`, elapsed 1200.1s. Non-CURRENT rows at close:
`lane_source_truth SOURCE_BLOCKED`, `etf_book_phase_atlas_write` / `aggr_paper` /
`year_line_reach_write` UNPROBED_TIMEOUT, `t35_open_fill_verify` STALE_UNPAYABLE (bm-a host),
`half_year_provenance_write` UNEXPLAINED_RED, `concentration_levers_write` + `concentration_levers`
STALE_UNPAYABLE, `etf_premium_universe_audit` (mid-write, now CHECK OK per above),
`premium_choice` (now ok per above). Remaining 46 rows unprobed.

## Honest notes

- The 12-18 snapshot is the **sina fallback** (published unit NAV), not an intraday IOPV —
  same reader as all 20 fallback files on disk; the face now says so in `entry_reader` and
  in its verdict sentence. The number CNY 638.12 is the gap to the session's published NAV.
- The explicit `--session` path is a hand-run re-capture, not the chain path; the chain's
  `etf_premium` leg itself was no-op on Sunday.
- No engine/exit_rules/T+1/cost changes; no planned task changes; zero GPU; zero cloud.
