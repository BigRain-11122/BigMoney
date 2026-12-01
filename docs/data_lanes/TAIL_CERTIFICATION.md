# Panel tail certification

As of 2026-12-01T06:12:24. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-11-30 | 2026-11-30 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-11-30 | 2026-11-30 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-11-30 | 2026-11-30 | yes | 5221/5221 | 5014 (96.04%) |
| ah_panel | 2026-11-25 | 2026-11-25 | yes | 188/188 | 185 (98.40%) |

## 4 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-01T00:41:07` (10/10 files unchanged)
- **repo**: carried from `2026-12-01T00:41:07` (11/11 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-11-26T10:25:02` (188/188 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (207 of 5221): 002667.csv, 002717.csv, 002897.csv, 300120.csv, 600237.csv, 600624.csv, 603197.csv, 603726.csv, 603819.csv, 603926.csv, 688121.csv, 688496.csv, 688543.csv, 688545.csv, 688548.csv, 688549.csv, 688550.csv, 688551.csv, 688552.csv, 688553.csv, 688556.csv, 688557.csv, 688558.csv, 688559.csv, 688560.csv …
- **ah_panel** (3 of 188): 01812.csv, 02249.csv, 02493.csv
