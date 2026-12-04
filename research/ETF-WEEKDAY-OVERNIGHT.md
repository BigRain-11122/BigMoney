# ETF overnight gap by weekday — is there a night worth avoiding?

Evidence cutoff **2026-12-03**. Face: `results/etf_weekday_overnight.json`.
Script: `scripts/etf_weekday_overnight.py` (`run` / `check`).

## Verdict

**NO_EDGE**

The worst night (Thursday close → Friday open) is −3.72 bp on the daily cross-sectional
mean, |t| = 0.85, negative in 6 of 7 full years. Avoiding it every week at a 3.0 bp
round-trip costs the same order as the gap itself: net **+0.38 pp/yr**, far below the
frozen +2.0 pp bar. There is no money here for the full pool.

## What was measured

`g[t] = open[t] / close[t-1] - 1` for every ETF in `data/daily` from 2020-01-02,
1,402 symbols, 3,317 gap readings after dropping 178 flip bars (|g| > 35%, the
share-count flip family).

| prev close | daily-mean (bp) | t | pooled symbol-day (bp) |
|---|---|---|---|
| Mon | +1.09 | 0.39 | +5.21 |
| Tue | −2.65 | −1.35 | −2.48 |
| Wed | −1.28 | −0.48 | −2.81 |
| **Thu** | **−3.72** | **−0.85** | **−7.92** |
| Fri | −1.07 | −0.55 | −0.28 |

## Two rulers, and why the verdict reads only one

The pooled symbol-day mean says −7.92 bp on Thursday night. The daily cross-sectional
mean says −3.72 bp with t = −0.85. They disagree because the pool is dominated by
sessions on which many young funds are listed: 1,400 ETFs on one day is **one**
observation, not 1,400 (r2381/r2433 — the denominator is part of the measurement).
A trader holding the book gets the second ruler, so the verdict reads it. Both are
printed on the face so neither can be quoted as if it were the other.

## By-turnover tiers (diagnostic, not a verdict)

| tier | worst-night mean (bp) | t | net pp/yr |
|---|---|---|---|
| top 50 | −3.94 | −1.23 | +0.49 |
| top 200 | −10.18 | −2.90 | +3.73 |

The top-200 tier is the only place the effect looks large, and even there |t| = 2.90 is
under the frozen 6.0 bar and clearing it is not automatic: this is a **reason to
preregister a tier-specific test next round**, not a reason to call this face GO.
Big funds (top 50) show nothing, which is the opposite sign of comfort — the book holds
big funds.

## What this changes

Nothing in production. The book keeps taking the overnight gap every night; there is no
evidence that spending two commissions a week to be flat over Thursday night earns its
cost on the names it actually holds.

## How this face stays current (r2455)

The face was published and then read by nobody, which is how a face quietly ends up
pricing a bar the panel left behind three sessions ago. Two things were fixed when it
was wired into `Tools/s6_chain_bmc.py`:

1. **`evidence_cutoff` was under-reporting.** It took the newest date in one weekday
   bucket (sessions whose previous close was a Monday, i.e. Tuesdays) instead of the
   panel it actually walked, so the printed cutoff sat up to four sessions behind the
   data — a reader comparing it to `data/daily` would have called the face stale
   forever and paid a rebuild on every pass. It now spans every bucket.
2. **The check reads the panel's date axis from the outside** (last 256 bytes per
   symbol, ~0.2 s, nothing recomputed). Three answers, not two: `ok` when the panel
   matches the face, `STALE` when the panel is genuinely ahead, and *still landing*
   when fewer than half the symbol files carry the new bar — a rebuild then would bake
   a partial session in and the face would look fresh afterwards (r2396).

`selftest` (7/7) drives all three answers and runs the real `check()` end to end on a
copy of the published face with a fake panel, so the gate is shown to speak rather than
assumed to.

