# QA -- etf_premium_unpriced_bounds (round 2623, bm-c)

Face: `scripts/etf_premium_unpriced_bounds.py`
Result: `results/etf_premium/UNPRICED-2026-12-08.json`
Cutoff: 2026-12-08 | generated 2026-12-08T22:09:58

## What was asked

The execution gate (`results/etf_premium/PREMIUM-2026-12-08.json`) prices 2 of its
5 legs and prints the other 3 as `missing` -- "板面无行，按「不知道」记，不按 0 记".
That is honest about the inputs and silent about the decision: a breach of
**8,252.24 CNY** against a **500 CNY** hurdle "does not depend on them" only if
those three legs are not deep discounts.

r2216's uncertainty bound (`over_hurdle.exposure_cny` / `bounded_total_cny`) is
**one-sided**: it prices the *date* ambiguity of legs that already have a price,
and can only push the total **up** (a label leg adds at most |its own move| x
amount). Nothing prices the other side.

## What the numbers say

**The ruler is the gate's own, and that is measured, not asserted.**
`ruler_witness` re-reads the gate's two priced legs against the in-repo panels:
for both, `price` == the official close on the 2026-12-08 bar and
`denominator_nav` == the same-day sina published NAV in
`results/etf_nav/source_dating.json` (510760: 1.27 / 1.2701; 159655: 1.927 /
1.7584 -- **2/2, proven=True**). So the missing legs can be priced on exactly
the same inputs; only the board snapshot lacked their rows.

**The three "unknown" legs are near par on that ruler (2026-12-08 close):**

| leg | close | same-day NAV | premium | on 86k plan |
|---|---|---|---|---|
| 512040 | 1.2220 | 1.2192 | **+0.2297%** | +198.17 CNY |
| 513690 | 1.1150 | 1.1260 | **-0.9769%** | -843.07 CNY |
| 159519 | 1.6820 | 1.6890 | **-0.4144%** | -357.57 CNY |
| sum | | | **-0.3873%** | **-1,002.47 CNY** |

**Repriced gate total = 7,249.77 CNY** (was 8,252.24), still **14.5x the 500
hurdle** -- `repriced_verdict = BREACH_HOLDS`.

**Break-even (what would erase the breach):** the three legs would have to
average **-2.9948%** (point estimate) or **-2.2735%** once the priced legs' own
ambiguity is taken from the low side (8,252.24 - 1,866.95 = 6,385.29 ->
500 - 6,385.29 = -5,885.29 CNY over 258,860.8 CNY).

**History, same ruler, 783 joint days (2023-08-31 .. 2026-12-01):** mean
+0.117%, sd 0.61pp, **worst joint day -1.9954%** (2024-10-11: 513690 -2.87%,
159519 -2.96%) -- still **0.28pp short of the easier break-even**, and it would
leave the total at **3,086.93 CNY**, above the hurdle. **0 days** at or below
either break-even. Verdict: `BREACH_HOLDS_UNDER_WORST_JOINT_DAY`.

**The wrong ruler would have said the opposite.** The panel's stored premium
column lags its NAV (`nav_date < date`), and that lag manufactures deep
discounts: **2025-04-07 reads -7.39% there, but was +2.43% / +3.41% premium on
same-day NAV**. On the as-published column 5 of 791 days sit at or below the
point break-even and the worst day would print a total of **-10,886 CNY** -- a
breach that vanishes into a huge saving. That column is kept in the face as a
negative control only, never used.

**Panel hygiene:** 1 glitch row excluded and counted (512040 2023-10-10,
+100.09% -- a NAV from another unit); 0 NAV disagreements when the same nav_date
appears twice.

## Evidence

| item | result |
|---|---|
| `selftest` | **19/19 PASS** (arithmetic, break-even inversion both arms, weighted mean, joint-day completeness, percentile ends, at-or-below incl. equality, deep-discount negative control, refused-leg INCOMPLETE, clean-gate N/A, 10-day history refused, digest content-addressed, glitch bound) |
| `run` | rc0, wrote `results/etf_premium/UNPRICED-2026-12-08.json` (6.7KB) |
| `check` | **rc0 CHECK OK**, re-derives from gate + dating face + daily panel + history (digest unchanged) |
| `check` STALE arms | digest moves when the gate, the dating face, a panel close or a history row moves; the face returns 4 rather than pretending to be current |

## What was not done / boundaries

- **Not wired into the CEO page or the gate face itself.** This round ran under
  `repo_write_contention` **rc3 CONTENTION** (r1927: new-file faces only, no
  shared-face edits, no S6 chain re-run). The page still prints "不知道" for
  these three legs; wiring this face into `etf_premium_face` is next round's
  call, not an omission here.
- The same-day history rebuild takes each day's NAV from a later row whose
  `nav_date` is that day -- finalised NAVs, not the evening flash. Restatements
  would appear in `history.nav_disagreements` (0 today).
- The window ends 2026-12-01 because the history's NAV column lags the bar;
  today's three legs are priced from the dating face, not from history.
- The bound is a history statement (783 days), not a guarantee: a first-ever
  deeper joint discount is not excluded by arithmetic.
