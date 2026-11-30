# ETF book — universe-leg audit (does each file join as the instrument it is?)

Evidence tail: **2026-11-27** · files scanned: **1725** · live stems: **1724** · verdict: **FAKE_MEMBERS_RANKED**

## Reading

the loader's key rule leaves 1 non-live file(s) with their own key; the widest is 510880_t73, which cleared both gates on 2850 session(s) while printing bars -- each such session is a day the cross-section could rank that file a second time next to the live face it duplicates; 48 twin group(s) do collapse to one key, so _dedupe removes them (benign); 1 live code(s) sit behind the 2026-11-27 tail yet are still past both gates at their own last bar, so a decision made on them would be priced on a stale bar: sz159650.

## Fake members (own key, but not a live code)

| stem | file | bars | first | last | exposure_days | amt@last (CNY) | still over gate |
|---|---|---:|---|---|---:|---:|---|
| 510880_t73 | 510880_t73.csv | 4784 | 2007-01-18 | 2026-09-22 | 2850 | 461664497 | yes |

## Twin groups (collapse to one key; benign)

| key | files |
|---|---|
| 159901 | 159901, sz159901 |
| 159915 | 159915, sz159915 |
| 159919 | 159919, sz159919 |
| 159920 | 159920, sz159920 |
| 159928 | 159928, sz159928 |
| 159934 | 159934, sz159934 |
| 159949 | 159949, sz159949 |
| 159980 | 159980, sz159980 |
| 159985 | 159985, sz159985 |
| 159992 | 159992, sz159992 |
| 159995 | 159995, sz159995 |
| 159996 | 159996, sz159996 |
| 510050 | 510050, sh510050 |
| 510300 | 510300, sh510300 |
| 510310 | 510310, sh510310 |
| 510330 | 510330, sh510330 |
| 510500 | 510500, sh510500 |
| 511010 | 511010, sh511010 |
| 511090 | 511090, sh511090 |
| 511260 | 511260, sh511260 |
| 512000 | 512000, sh512000 |
| 512010 | 512010, sh512010 |
| 512100 | 512100, sh512100 |
| 512170 | 512170, sh512170 |
| 512200 | 512200, sh512200 |
| 512400 | 512400, sh512400 |
| 512480 | 512480, sh512480 |
| 512660 | 512660, sh512660 |
| 512690 | 512690, sh512690 |
| 512710 | 512710, sh512710 |
| 512720 | 512720, sh512720 |
| 512800 | 512800, sh512800 |
| 512880 | 512880, sh512880 |
| 512980 | 512980, sh512980 |
| 513050 | 513050, sh513050 |
| 513100 | 513100, sh513100 |
| 513180 | 513180, sh513180 |
| 513500 | 513500, sh513500 |
| 513520 | 513520, sh513520 |
| 515000 | 515000, sh515000 |
| 515030 | 515030, sh515030 |
| 515050 | 515050, sh515050 |
| 515170 | 515170, sh515170 |
| 515220 | 515220, sh515220 |
| 515790 | 515790, sh515790 |
| 518880 | 518880, sh518880 |
| 588000 | 588000, sh588000 |
| 588080 | 588080, sh588080 |

## Laggards (live code behind the tail)

| stem | file | last | ref tail | bars | over gate at tail |
|---|---|---|---|---:|---|
| sh512390 | sh512390.csv | 2026-09-04 | 2026-11-27 | 1877 | no |
| sh530080 | sh530080.csv | 2026-11-12 | 2026-11-27 | 435 | no |
| sz159528 | sz159528.csv | 2026-11-18 | 2026-11-27 | 607 | no |
| sh563280 | sh563280.csv | 2026-11-23 | 2026-11-27 | 631 | no |
| sz159650 | sz159650.csv | 2026-11-25 | 2026-11-27 | 989 | yes |

