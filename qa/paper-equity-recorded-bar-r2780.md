# QA — paper_equity_recheck: the one-bar excuse after a rotation (r2780)

## Defect

`scripts/paper_equity_recheck.py` R3 excused a reader copy written before the bar
close only if it equalled *the previous bar* rebuilt as
`current quantity × previous close + current cash`. That arithmetic is only the
previous bar when the book did not trade at the ledger's bar. On 2026-12-11 the
paper book rotated (COMPOSITE-CE-01 opened 510050 with `hold_days=1`), so the
rebuilt number belonged to no bar and five readers were printed as a book breach:

```
R3 COMPOSITE-CE-01 is older than the bar (2026-12-11T06:19:57 < cutoff 2026-12-11 15:30)
but does not reproduce the prior bar either: 993406.33 vs 998398.24 (rel 5.00e-03)
```

The copy 993,406.33 is, to the cent, the **2026-12-09** export bar
(`results/paper_export/export-2026-12-09.json`), which the 12-11 06:19 scorecard
could legitimately carry — the scorecard is simply two bars behind, not wrong.

## Fix

1. `recorded_export_equities()` — reads the `paper_export/export-*.json` dailies
   (the only record of what the book was worth on an earlier bar) into
   `[(bar, {trader: equity})]`.
2. In R3, before the prior-bar rebuild: if the copy matches an **earlier recorded
   bar** within `AMOUNT_TOL`, it is `STALE_BY_GENERATION` with `stale_source_bar`
   — provably a stale copy, not a breach.
3. When the fall-through still flags a row and the ledger traded at its bar
   (`hold_days <= 1`), the message now says the prior-bar rebuild used post-trade
   quantities and that the row alone does not say the book is wrong.

The all-exit blind spot of `hold_days` is documented: it only words the message,
never excuses a number.

## Evidence

- selftest **23/23 PASS**, including the new leg R3e ("a copy that equals an
  earlier RECORDED bar after a rotation is stale, not a breach") and the retained
  R3c ("matches neither bar is still a breach").
- live face: `verdict=PASS traders=6 total_equity=5954114.11 problems=0
  reader_stale=5` — each stale row names its source bar, e.g.
  `COMPOSITE-CE-01 scorecard 993406.33 = the recorded 2026-12-09 bar 993406.33
  (ledger 997145.09, d -3738.76)`.

## Not claimed

- The reader (strategy_scorecard) is still two bars behind; the face discloses it
  rather than curing it — the cure is a scorecard run, not a change to the ruler.
- The other still-red smoke rows (`etf_book_premium_leak` NO_IOPV_SNAPSHOT,
  `etf_book_ceo_page` selftest 2 FAIL, `etf_book_forward` selftest timeout) were
  not touched this round.
