# QA · futures_panel_gaps read the listing date, not the last bar (r2870)

- machine: `bm-c` · round 2870 · dept 工程/研究
- files: `scripts/futures_panel_gaps.py` · `results/futures_panel_gaps.json` ·
  `qa/futures-gaps-last-bar-r2870.md`

## The defect

`_panel()` set `last = lines[1].split(",")[0]` — the **first** data row.  Every contract
CSV in `data/futures_contracts/` is ascending (IC2612: `2026-04-20` → `2026-12-18`), so
every `last` was the contract's **listing date**, and the face's own clock (`panel_max`,
`panel_min`, `evidence_cutoff`) was the newest listing, not the newest bar.

Consequences, measured on the 12-20 disk:

| field | published before | after |
|---|---|---|
| `census.panel_last_bar` | 2026-09-21 | **2026-12-18** |
| `census.panel_first_bar` | 2018-10-22 | **2019-03-15** |
| `evidence_cutoff` | 2026-09-21 | **2026-12-18** |
| `expired_before_window` | 63 | **78** |
| `expired_inside_window` | 16 | **1** (IM2207) |

The 15 extra "inside" contracts (IC1810…IH1902, expiry 2018-10..2019-02) had died before
the panel's oldest run began; they were not a collection gap.  The CEO page sentence
"16 个寿命压在窗内——只有这一组才可能是我们漏采" therefore overstated our own gap
15-fold.

## Fix

- `_panel(panel_dir=None)`: `last = lines[-1].split(",")[0] if rows else None`; optional
  directory so the selftest can point it at a temp panel.
- New selftest legs L19–L21 build a two-row ascending CSV plus a header-only file in a
  tempdir and pin the reader + the resulting `classify()` clock.
- `--selftest`: **21/21 PASS**.

## Re-derived face

- `python scripts/futures_panel_gaps.py --probe --write` (network, ~25 s):
  census 418 files / 335 with bars / 83 header-only / not_listed_yet 4 /
  before 78 / inside 1;
  probe `IM2207` → 0 rows; before-sample (IC1701, IF1701, IF1902, IH1902) → 0 rows;
  controls `IC1903` 1 row, `IM2512` 165 rows → control held;
  verdict **SOURCE_SERVES_NONE_CONTROL_HELD** (unchanged, now on a correct clock).
- `--check` → `CHECK_OK census_idle verdict=SOURCE_SERVES_NONE_CONTROL_HELD` rc0.

## Not done (next round)

- `docs/live_usage/LIVE-latest.md` (last built 2026-12-13) still carries the old
  63 / 16 sentence until its own page leg re-renders from the new face.
- `update_futures_contracts` (checkonly red, rc2 SOURCE_UNAVAILABLE): the four 2027-01
  contracts exist as header-only shells (`IC2701`…`IM2701`) while the source already
  serves 20 bars each (2026-11-23..2026-12-18); `live_symbols` only reads files that
  have rows, so the collector cannot roll into them.  Defect identified, not fixed here.

## Verification

- `futures_panel_gaps --selftest` 21/21; `--check` rc0; re-probe rc0.
- Checkonly sweep r2870 (detached, 900 s budget): continued from 82/262 under the same
  chain sha; the face this round is a check-only leg whose script digest changed, so the
  next sweep re-probes it (r1934 cache key).
