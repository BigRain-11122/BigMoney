# Panel tail certification

As of 2026-12-26T19:30:54. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10659 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-25 | 2026-12-25 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-25 | 2026-12-25 | yes | 11/11 | 9 (81.82%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-25 | 2026-12-25 | yes | 5221/5221 | 132 (2.53%) |
| ah_panel | 2026-12-18 | 2026-12-18 | yes | 189/189 | 180 (95.24%) |

## 2 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-12-20T19:14:37` (189/189 files unchanged)

## The newest bar is held by a handful of symbols

A tail that only a few files reach is not a statement about the panel; it is one symbol's last bar quoted as the panel's.

- **astock_daily**: `2026-12-25` is held by 132 of 5221 symbols (2.53%); 5089 sit behind it.

## Symbols whose last bar is behind the panel's newest bar

- **repo** (2 of 11): GC001.csv, R-001.csv
- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (5089 of 5221): 000558.csv, 000559.csv, 000560.csv, 000561.csv, 000563.csv, 000564.csv, 000565.csv, 000566.csv, 000567.csv, 000568.csv, 000570.csv, 000571.csv, 000572.csv, 000573.csv, 000576.csv, 000581.csv, 000582.csv, 000586.csv, 000589.csv, 000590.csv, 000591.csv, 000592.csv, 000593.csv, 000595.csv, 000596.csv …
- **ah_panel** (9 of 189): 00668.csv, 01812.csv, 02249.csv, 02359.csv, 02475.csv, 02493.csv, 03661.csv, 03986.csv, 06809.csv
