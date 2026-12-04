# Panel tail certification

As of 2026-12-04T09:04:56. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-03 | 2026-12-03 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-03 | 2026-12-03 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-03 | 2026-12-03 | yes | 5221/5221 | 2664 (51.02%) |
| ah_panel | 2026-12-03 | 2026-12-03 | yes | 188/188 | 181 (96.28%) |

## 4 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-04T02:22:32` (10/10 files unchanged)
- **repo**: carried from `2026-12-04T05:28:15` (11/11 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-12-04T05:28:21` (188/188 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (2557 of 5221): 000856.csv, 000877.csv, 001335.csv, 002408.csv, 002455.csv, 002717.csv, 300420.csv, 301155.csv, 301286.csv, 301287.csv, 301288.csv, 301289.csv, 301290.csv, 301291.csv, 301292.csv, 301293.csv, 301295.csv, 301296.csv, 301297.csv, 301298.csv, 301299.csv, 301300.csv, 301301.csv, 301302.csv, 301303.csv …
- **ah_panel** (7 of 188): 00668.csv, 01812.csv, 02208.csv, 02249.csv, 02493.csv, 03661.csv, 03986.csv
