# QA — the weekday-overnight face gets a reader (r2455)

Product: `scripts/etf_weekday_overnight.py` gains an outside-the-face freshness leg plus a
`selftest`; `Tools/s6_chain_bmc.py` gains the leg; `results/etf_weekday_overnight.json` and
`research/ETF-WEEKDAY-OVERNIGHT.md` re-derived on the 2026-12-03 bar.

## What was wrong

Two defects, one hidden by the other.

1. The face was an **orphan**: published yesterday, no leg on the chain, nothing re-derived
   it. Measured on this round's first read, it was priced on **2026-12-01** while the panel
   ran to **2026-12-03** (1,715/1,725 symbol files). Two sessions of drift inside one day,
   and every later day would have added one more.
2. Its own `check()` re-derived only from itself (verdict predicate, net arithmetic, row
   completeness) — the closed-loop shape of r1850/r1311 — so it could say "this file
   disagrees with itself" but never "this file is behind the panel".

## What changed

| file | change |
|---|---|
| `scripts/etf_weekday_overnight.py` | `panel_tail_dates()` (last 256 B per symbol, ~0.2 s) + `freshness_read()` three-way decision + `check()` returns 2 with the word `STALE`; new `selftest` (7 legs) |
| `Tools/s6_chain_bmc.py` | one leg `etf_weekday_overnight` (check/run pair) appended to `LEGS` |
| `research/ETF-WEEKDAY-OVERNIGHT.md` | new「How this face stays current」section recording both fixes |

### The cutoff bug found by wiring it

`evidence_cutoff` was `max(prev_days[0])` — the newest date in **one weekday bucket**
(sessions whose previous close was a Monday, i.e. Tuesdays), not the panel the face walked.
It therefore understated its own coverage by up to four sessions. Left alone, any outside
reader comparing the face to `data/daily` would have called it STALE **forever** and the
chain would have paid a full rebuild on every pass — the r1345 trap (a gate permanently red
on inherited state gets loosened, or gets paid for nothing). Now `max` spans every bucket.

### Three answers, not two

`freshness_read(cutoff, bars, total)` returns `ok` / `landing` / `stale`. A bar carried by
fewer than half the symbol files is **landing**, not stale: rebuilding then would bake a
partial session in, and the face would look fresh afterwards (r2396, one layer down). Only
`stale` prints the word the chain pays on; `landing` prints why it declined.

## Evidence

- `python scripts/etf_weekday_overnight.py selftest` → **7/7 PASS**: three pure-decision legs
  (drift→stale, half-landed→landing, same-bar→ok, unreadable→unknown) plus three legs that
  drive the **real** `check()` on a copy of the published face against a fake 4-file panel —
  drift → rc2 + `STALE`, current → rc0 + `== face`, landing → rc0 + `still landing`.
- Before the cutoff fix: `check` → `check STALE: panel has bars through 2026-12-03
  (1715/1725 files), face priced on 2026-12-01` rc2. After: `check ok … (panel 2026-12-03 ==
  face 2026-12-03)` rc0.
- Chain selftest `--selftest`: **19/19 PASS** (leg table still consistent after the append).
- Live legs, four-run slice: `--only=etf_weekday_overnight,etf_book_month_concentration,
  etf_book_year_boundary,capacity_caveat_drift_audit --round=2455` → **4/4 rc0**
  (0.6 s / 1.4 s / 0.9 s / 0.1 s).
- Re-derive kept the verdict and every number: Thu −3.72 bp, t = −0.85, 6/7 negative years,
  net +0.38 pp/yr → **NO_EDGE**; top-200 tier −10.18 bp (t = −2.90, net +3.73 pp) stays a
  diagnostic and a prereg candidate, not a GO.

## Not done (honest)

- Full smoke launched detached at `results/_smoke_r2455.out.txt`; the round did not wait for
  it (~950 s). Its result is reported next round, not claimed here.
- The rest of the chain (460 legs) was not run this round; only the touched neighbourhood.
- The top-200 tier prereg is **not** written this round: the frozen criterion in this face
  forbids reading a tier as a verdict, and the prereg needs its own id and cost/capacity
  axes rather than a copy of this file.
