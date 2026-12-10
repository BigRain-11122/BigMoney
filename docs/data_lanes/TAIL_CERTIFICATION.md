# Panel tail certification

As of 2026-12-10T03:28:52. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-09 | 2026-12-09 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-09 | 2026-12-09 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-09 | 2026-12-09 | yes | 5221/5221 | 666 (12.76%) |
| ah_panel | 2026-12-08 | 2026-12-08 | yes | 188/188 | 161 (85.64%) |

## 2 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-12-09T08:16:19` (188/188 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (4555 of 5221): 000011.csv, 000017.csv, 000026.csv, 000049.csv, 000411.csv, 000533.csv, 000534.csv, 000538.csv, 000539.csv, 000553.csv, 000555.csv, 000558.csv, 000559.csv, 000560.csv, 000561.csv, 000563.csv, 000564.csv, 000565.csv, 000566.csv, 000567.csv, 000568.csv, 000570.csv, 000571.csv, 000572.csv, 000573.csv …
- **ah_panel** (27 of 188): 00168.csv, 00323.csv, 00347.csv, 00470.csv, 00501.csv, 00668.csv, 00728.csv, 00902.csv, 00991.csv, 01336.csv, 01618.csv, 01812.csv, 02249.csv, 02338.csv, 02475.csv, 02493.csv, 02600.csv, 02601.csv, 02676.csv, 02865.csv, 03200.csv, 03661.csv, 03986.csv, 06099.csv, 06196.csv …
