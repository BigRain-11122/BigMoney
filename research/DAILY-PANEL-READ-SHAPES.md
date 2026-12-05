# Which face of `data/daily` does each consumer actually see — 48 instruments or 1,676?

**Round** r2491 · bm-c · evidence cutoff 2026-12-06 · face `scripts/daily_panel_read_shape_audit.py`
**Answers** r2490's open question: *"the 42 do not dedupe in their own file — how many are really exposed?"*

## 1. The panel is not "48 instruments stored twice"

r2490 measured the directory and described it as 48 instruments duplicated. That
arithmetic is right; the **reading direction** it implies is wrong, and it changes
who is in trouble.

| measured on disk | count |
|---|---|
| csv files | 1,725 |
| live stems (`sh`/`sz` prefixed or bare 6-digit) | 1,724 |
| **bare** 6-digit stems | **48** |
| exchange-**prefixed** stems | **1,676** |
| distinct instruments after canonicalizing | **1,676** |
| twins (same instrument, two filenames) | 48 |
| frozen research slices | 1 (`510880_t73.csv`) |

The 1,676-instrument panel lives under **prefixed** names. The bare names are a
48-instrument minority — the core48 face that starts 2020-01-02.

Two consequences, opposite in sign:

- `f[:-4].isdigit()` (the idiom in 17 of r2490's 42) **does not double-count**:
  it selects the 48-instrument face and turns its back on 1,628 instruments
  (**2.86%** of the panel). Safe from duplication, silently narrow.
- `glob("*.csv")` with no guard sees 1,725 stems: 48 instruments twice, plus
  `510880_t73` handed to the symbol loop as if it were an instrument.

Both run clean and print numbers. Nothing raises.

## 2. The shared loader does not dedupe — the callers decide

- `config/settings.py` — `PATHS.daily_dir` is a **path string**. Zero dedupe.
- `live/paper.py:173` — `if not (f.endswith(".csv") and f[:-4].isdigit()): continue`
  → the production paper book reads the **core48** face.
- `knowledge/panel_gate.py:124` — `scan_daily_dir` canonicalizes stems, refuses
  twins after canonicalization, and `serving_file` picks the canonical face.

So "going through `PATHS.daily_dir`" guarantees nothing. The face is decided at
the loop guard.

## 3. r2490's 42, split by executed guard

Each site's **own guard expression** is executed against the real 1,725-file
listing (not read and guessed):

| face | files | what they see |
|---|---|---|
| `CORE48_ONLY` | **17** | ≤48 stems → core48 face, no duplication, 97% of the panel invisible |
| `ALL_FILES_INCL_PHANTOMS` | **11** | 1,725 stems and they open the files → 48 counted twice + 1 phantom symbol |
| `COUNTS_PATHS_ONLY` | **10** | 1,725 stems but no file is ever opened → counts paths, mis-prices nothing |
| `DEDUPED_FULL` | **4** | canonicalize or twin-key → 1,676 once |
| `UNMEASURABLE` | 0 | — |

Whole-repo census (scripts + Tools + firm + live + monitor): `CORE48_ONLY` 22,
`ALL_FILES_INCL_PHANTOMS` 25, `COUNTS_PATHS_ONLY` 34, `DEDUPED_FULL` 4.

The 11 that both overcount and read prices:
`build_premium_panel.py`, `cn_trend_etf_p1.py`, `etf_top200_overnight_cell.py`,
`etf_top200_overnight_cost_leg.py`, `etf_weekday_overnight.py`,
`p4_batch2_gates.py`, plus five `update_*` whose glob is a **calendar fallback**
(they take the first readable file's dates, so a frozen slice is harmless there —
printed, not hidden).

The 17 that read only the core48 are the more interesting half: they are screens
and screens' nulls (`p2_null_calibration`, `mass_trial_w1`, `shortline_p1_ic`,
`regime_calibration`, …). A screen calibrated on 48 ETFs is not wrong — it is a
**48-ETF statement**, and it must not be cited as if it covered the 1,676.

## 4. The bare face is also the *short* history

Measured on the 48 twins, first bar of each file:

- **37 of 48**: the bare file starts later than its prefixed twin.
- Worst case 14.92 years (`159901`: 2006-04-24 → 2020-01-02); then `159915`
  8.08 y, `159919` 7.67 y, `159920` 7.25 y, `159928` 6.33 y.

So a `isdigit()` reader loses both breadth (48 vs 1,676) and depth (up to 15
years) — again without any error.

## 5. What to do with this

1. A face's universe line should print **which guard produced it**. Until then,
   the audit is this file: run `check` before citing a panel-wide number.
2. `510880_t73`-style slices must never reach a symbol loop; that is a reader
   bug, not a data bug.
3. A no-guard reader that wants all 1,676 instruments should canonicalize
   (`knowledge/panel_gate.stem_key` / `serving_file`), not take stems.

## 6. Honest limits

- Source-level plus guard execution; no cross-section was actually run. A file
  classified `CORE48_ONLY` could still open a specific file by name elsewhere —
  the census reports the sites it found, not a proof of the whole file.
- The `opens_files` axis is a window heuristic (`read_csv|open(|io.open|csv.reader|
  readlines` within 9 lines). It separates counters from readers well enough to
  name 10 counters, but it has not been hand-checked file by file.
- `purpose` per site is not inferred; a `NO_GUARD` site that collects paths only
  for a calendar is labelled by `opens_files`, not by intent.
- The 1,725 stems include 1 frozen slice here; other slices may be added later and
  this face will name them automatically (`frozen_slices`), but the phantom list
  printed is capped at 5 samples.

## 7. Evidence

```
python scripts\daily_panel_read_shape_audit.py selftest   -> 12/12 PASS
python scripts\daily_panel_read_shape_audit.py run        -> rc0, face written
python scripts\daily_panel_read_shape_audit.py check      -> CHECK_OK (... core48_only=22 full=4 all_files=25)
```

Self-test legs include four negative controls: a bare-digit guard must keep only
bare stems; an enumeration of `data/minute_feed` or `data/astock_daily/per` must
**not** be a site even though the word `daily` is in the window; an alias bound to
`data/daily` must be a site; an unevaluable guard returns `None`, never `0`.
