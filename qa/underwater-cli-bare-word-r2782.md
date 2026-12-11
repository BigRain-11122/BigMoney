# QA — `etf_book_underwater`: a bare word was decoration, and `check` rewrote the face (r2782)

## Defect

The CEO page's last red leg was

```
[134/135] FAIL L109 underwater: the live face is read and the worst wait is the payload's own number
  | status=drifted max_bars=None
```

`underwater_face()` returns `drifted` when the producer's own `check()` says the
published face is stale. The panel had moved 2026-12-10 → 2026-12-11 and the
chain's stale arm had not yet re-run this writer, so the face still priced the
previous bar — the page refused to print a wait rather than print yesterday's.

While diagnosing it, `python scripts/etf_book_underwater.py check` returned rc0
and printed a *summary*, which was read as "the check passes". It did not pass:
`main()` declared a positional `cmd` and never looked at it, so the word `check`
fell through to `run()` and **rewrote the face**. A check that rewrites can never
say STALE (r1850 family), and a typo silently becomes a write (r2445 family,
third instance on this host).

## Fix

1. `CMDS = ("run", "check", "selftest")`; `main()` dispatches on the word and
   rejects anything else with rc2 **before** touching the output path.
2. Selftest legs L18/L19 pin it by hashing the target file around two `main()`
   calls: `check` must leave the bytes identical, an unknown word must exit 2 and
   leave the bytes identical.

## Evidence

- `python scripts/etf_book_underwater.py --selftest` → **19/19 PASS** (L18, L19 new).
- `python scripts/etf_book_underwater.py check` → `check OK (DESCRIPTIVE, cutoff 2026-12-11)` rc0.
- `python scripts/etf_book_underwater.py chek` → rc2, "nothing was written".
- The face itself was refreshed by its own writer (control arm `CONTROL_REPRODUCED`,
  delta CAGR 0.0 / maxDD 0.0): bars 1,681 → 1,682, last bar 2026-12-10 → 2026-12-11.
- `python scripts/etf_book_ceo_page.py selftest` → **494/494 PASS** (was 493/494).

## Numbers now on the page

Worst start (bought 2021-09-14) got its money back after **350 trading days**
(2023-03-01); median 1 day; 90% of starts within 14 days; 18 of 1,682 starts
(1.07%) are still under water on the last bar and are reported as such, never as 0.
