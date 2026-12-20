# QA · futures contract writer rolls future header-only shells (r2871)

- machine: `bm-c` · round 2871 · dept 工程/数据
- files: `scripts/update_futures_contracts.py` · `scripts/futures_panel_provenance.py` ·
  `data/futures_contracts/{IC,IF,IH,IM}2701.csv` ·
  `results/futures_contracts_refresh.json` · `results/futures_panel_provenance.json` ·
  `results/futures_panel_gaps.json` · `qa/futures-contracts-shell-live-r2871.md`

## The defect

`update_futures_contracts.live_symbols()` only looked at files that already had bars.
A contract that exists on disk as a header-only shell cannot be dated by a last bar,
so it was never fetched even when its delivery month is still ahead and the source
already serves it.

Measured before the fix (panel cutoff 2026-12-18):

- `data/futures_contracts/` had 418 files: 335 with bars, 83 header-only.
- Four header-only files were next-month contracts: `IC2701`, `IF2701`, `IH2701`,
  `IM2701` (delivery 2027-01), while `futures_panel_gaps` filed them as
  `not_listed_yet=4`.
- A direct source read for `IC2701` returned **20 rows**, `2026-11-23..2026-12-18`.
- The writer's live set was only the four 2612 contracts (`IC2612`, `IF2612`, `IH2612`,
  `IM2612`), and the check-only sweep showed `update_futures_contracts` red
  (`UNEXPLAINED_RED` / `SOURCE_UNAVAILABLE`) after the 12-20 19:17 DNS-failed pass.

## Fix

- `scripts/update_futures_contracts.py`
  - `expiry_month(sym)` parses the contract's `YYMM` code (`IC2701` -> `2027-01`).
  - `panel_state(..., with_header_only=True)` reports header-only names alongside the
    dated contract map.
  - `live_symbols(..., header_only=...)` adds valid header-only shells whose delivery
    month is **strictly after** the panel's own month; expired shells, current-month
    shells and malformed names stay out.
  - `run()` records `header_only_future` in the refresh face and fetches those shells.
  - New selftest legs L9–L10 pin expiry parsing and the future/expired boundary:
    **10/10 PASS**.
- `scripts/futures_panel_provenance.py`
  - `_recompute_live()` splits dated bars and header-only names the same way and calls
    the writer's shared `live_symbols()` (no second copy of the rule).
  - `pick_rule` now states the header-only-ahead clause.
  - New selftest leg L8 pins a future shell as live and `agree=True`: **13/13 PASS**.
- `scripts/futures_panel_gaps.py` needed no code change; its census moved when the four
  shells acquired rows and the existing probe was carried forward.

## Before / after

| face field | before | after |
|---|---|---|
| `futures_contracts_refresh.live` | 4 contracts | **8 contracts** (`2612` + `2701`) |
| `contracts_with_bars` | 335 | **339** |
| `contracts_header_only` | 83 | **79** |
| `not_listed_yet` | 4 | **0** |
| `expired_before_window` | 78 | 78 |
| `expired_inside_window` | 1 (`IM2207`) | 1 (`IM2207`) |
| new rows materialized | 0 | **80** (20 per 2701 contract, 2026-11-23..12-18) |

Live run:

```
python scripts/update_futures_contracts.py run
-> {"verdict": "ADVANCED", "panel_max_before": "2026-12-18",
    "panel_max_after": "2026-12-18",
    "live": ["IC2612","IC2701","IF2612","IF2701","IH2612","IH2701","IM2612","IM2701"],
    "appended_rows": 80, "mismatch": []}  rc0
```

`IC2701.csv` now starts 2026-11-23 and ends 2026-12-18 with 20 rows; the same 20-row
shape holds for `IF2701`, `IH2701`, `IM2701`.

## Verification

- `py_compile scripts/update_futures_contracts.py scripts/futures_panel_provenance.py` rc0.
- `update_futures_contracts --selftest` 10/10 PASS.
- `futures_panel_provenance --selftest` 13/13 PASS.
- `update_futures_contracts --check` rc0 (`ok=true`, verdict `ADVANCED`).
- Targeted S6 chain (round 2871): `update_futures_contracts` rc0 (`ALREADY_CURRENT`
  19.3s), `futures_panel_provenance` rc0 (8 live, 418 on disk / 339 with bars / 331
  dead tails), `futures_panel_gaps` rc0.
- `futures_panel_provenance --check` rc0; `futures_panel_gaps --check` rc0
  (`CHECK_OK census_idle verdict=SOURCE_SERVES_NONE_CONTROL_HELD`, carried probe still
  IM2207=0 rows / controls held).
- `pool_dualrun_reconcile.py run` ZERO-DRIFT (751 entries, streak 51);
  `attrition_ledger_guard.py scan` CLEAN (4 ledgers).
- No GPU, no cloud, no scheduled task touched.

## Not done / next pointers

- Check-only sweep was at 123/262 with 3 known reds before this fix; a fresh 900s
  detached slice can resume from the checkpoint under the updated script digests.
- The 79 remaining header-only files are 78 pre-window expired shells plus `IM2207`;
  the gap probe still reports `SOURCE_SERVES_NONE_CONTROL_HELD` for them.
- Downstream pages that embed the old 83-header-only / 4-not-listed census need their
  own render leg to pick up 79 / 0.
