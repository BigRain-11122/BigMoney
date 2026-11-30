# QA — universe-leg audit (r2329, bm-c)

**Job:** name, mechanically, which file in `data/daily` joins the cross-section as the
instrument it actually is — and which joins as a duplicate or on a stale bar.

**Artifact (new-file face, built under a write-contention window):**
`scripts/etf_book_universe_leg_audit.py` → `results/etf_book_universe_leg_audit.json`
+ `research/ETF-BOOK-UNIVERSE-LEG-AUDIT.md`.

## Why this question
`etf_composite_pf._stem_key` collapses `<code>.csv` and `sh|sz<code>.csv` twins (r1257).
It only strips a `sh`/`sz` prefix in front of six digits; any other stem keeps its OWN
name as its key. A dated slice like `510880_t73.csv` is exactly such a stem, so it enters
`data/daily` as its own instrument and is ranked a second time beside the live
`sh510880.csv` face.

## Needle (verified, not asserted)
- Verdict: **FAKE_MEMBERS_RANKED**.
- `510880_t73` (T-73 frozen slice, tail **2026-09-22**) cleared **both** gates
  (`>=120` bars and `>=20M` 20d amount) on **2,850 sessions** while it was printing bars.
  Each such session is one on which a five-name book could hold `510880` in **two** slots.
- `still_over_gate_at_tail = true` for the slice, but it is frozen — past `2026-09-22` its
  `close*volume` is NaN, so it fails the amount gate on *today's* decision. The exposure
  is **historical** (the backtest window), not a live selection.
- 5 live laggards behind the `2026-11-27` tail; **1** still over both gates at its own tail
  — `sz159650` (last **2026-11-25**, ~132.8M 20d amount): a decision made on it would be
  priced two sessions stale.
- 48 twin groups collapse to one key and are benign (`_dedupe` merges them).

## The three names the heartbeat flagged as "unqueried"
`159655`, `513650`, `513500` all print a **2026-11-27** tail bar (fresh). `513500` exists as
two files (`513500.csv` from 2020-01-02 and `sh513500.csv` from 2014-01-15, identical tail) —
a benign twin that `_dedupe` collapses to the wide face. **"unqueried" is now closed: fresh,
not missing.**

## Verification
- `--selftest` **OK** (parity of local `_stem_key` against `etf_composite_pf._stem_key`
  on nine real stems; fake named; twin grouped; laggard named; negative control).
- `run` rc0 — 1,725 files, 1,677 live stems, tail `2026-11-27`.
- `--check` rc0 — face reproduces byte-for-byte on a fresh scan.
- Negative control: hand-edit `exposure_days` 2850→2849 → `--check` **rc3**, names the
  moved field; restored → rc0.

## Honesty rails (do not overclaim)
- `exposure_days` is an **upper bound** ("could have been selected on N days"), not
  "was selected". Proving selection requires replaying the scorer: not in this face.
- A laggard is judged by its own last bar vs the live tail, never by "is it in the book"
  (stale panel vs no-data look identical — r1850 family).

## Not done (disclosed)
- The fix itself (`_stem_key` should also strip/refuse a `_t*` suffix, or `build_panel`
  should skip non-live stems) touches a **shared face** (`etf_composite_pf.py`) and is
  deliberately **not** written in this contention window. Pointer only:
  `etf_composite_pf._load_prices` returns `510880_t73` as its own symbol and `_dedupe`
  leaves it there.
- Chain leg / smoke leg / methodology card not wired (shared faces, deferred).
