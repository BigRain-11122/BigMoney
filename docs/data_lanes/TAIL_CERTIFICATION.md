# Panel tail certification

As of 2026-12-04T16:12:25. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-03 | 2026-12-03 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-03 | 2026-12-03 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-03 | 2026-12-03 | yes | 5221/5221 | 5195 (99.50%) |
| ah_panel | 2026-12-03 | 2026-12-03 | yes | 188/188 | 181 (96.28%) |

## 4 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **repo**: carried from `2026-12-04T05:28:15` (11/11 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **astock_daily**: carried from `2026-12-04T15:27:05` (5221/5221 files unchanged)
- **ah_panel**: carried from `2026-12-04T05:28:21` (188/188 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (26 of 5221): 000856.csv, 000877.csv, 001335.csv, 002408.csv, 002455.csv, 002717.csv, 300420.csv, 301155.csv, 600105.csv, 600172.csv, 600180.csv, 600308.csv, 600438.csv, 600444.csv, 600540.csv, 600803.csv, 600901.csv, 601500.csv, 603010.csv, 603030.csv, 605180.csv, 605289.csv, 688059.csv, 688121.csv, 688208.csv …
- **ah_panel** (7 of 188): 00668.csv, 01812.csv, 02208.csv, 02249.csv, 02493.csv, 03661.csv, 03986.csv
