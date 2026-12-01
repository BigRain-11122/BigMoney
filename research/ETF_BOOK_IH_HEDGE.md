# IH as a hedge for the ETF book

Cutoff 2026-11-30 | book bars 1598 (2020-01-06..2026-11-30) | IH IH, one lot 846480 CNY.

## What the hedge would have to be

| reading | value |
| --- | --- |
| book beta to IH | 0.0747 |
| correlation | 0.142 |
| share of book variance an index hedge could remove | 2.0% |
| splice days dropped | 85 |

## Same beta on the days that hurt

| slice | n | beta | corr |
| --- | --- | --- | --- |
| book_down | 710 | 0.0772 | 0.199 |
| book_up | 888 | 0.0265 | 0.071 |
| ih_le_-1 | 236 | 0.3124 | 0.424 |
| ih_le_-2 | 52 | 0.6035 | 0.751 |

## A correctly sized short, at several multiples of beta

| k (x beta) | mean/yr | vol | sharpe | maxdd |
| --- | --- | --- | --- | --- |
| 0.00 | 0.0962 | 0.1003 | 0.959 | -0.1079 |
| 0.25 | 0.0953 | 0.0998 | 0.955 | -0.1068 |
| 0.50 | 0.0945 | 0.0995 | 0.949 | -0.1056 |
| 1.00 | 0.0928 | 0.0992 | 0.935 | -0.1084 |
| 1.50 | 0.0911 | 0.0995 | 0.915 | -0.1144 |

## Can it actually be traded

| capital | unit/1beta target | 1x beta executable | capital for one lot at 1 beta |
| --- | --- | --- | --- |
| 1,000,000 | 11.33x | no | 11,326,280 |
| 3,000,000 | 3.78x | no | 11,326,280 |
| 5,000,000 | 2.27x | yes | 11,326,280 |
| 10,000,000 | 1.13x | yes | 11,326,280 |
| 20,000,000 | 0.57x | yes | 11,326,280 |

## Verdict

**UNEXECUTABLE_AT_THIS_SIZE.** One IH lot is 11.33x the short beta asks for at 1,000,000 CNY, so the only tradeable version of this hedge is an oversized short, not a hedge.

