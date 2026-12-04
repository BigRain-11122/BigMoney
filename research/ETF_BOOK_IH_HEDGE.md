# IH as a hedge for the ETF book

Cutoff 2026-12-03 | book bars 1601 (2020-01-06..2026-12-03) | IH IH, one lot 839820 CNY.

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
| book_up | 891 | 0.0267 | 0.071 |
| ih_le_-1 | 236 | 0.3124 | 0.424 |
| ih_le_-2 | 52 | 0.6035 | 0.751 |

## A correctly sized short, at several multiples of beta

| k (x beta) | mean/yr | vol | sharpe | maxdd |
| --- | --- | --- | --- | --- |
| 0.00 | 0.0973 | 0.1002 | 0.971 | -0.1079 |
| 0.25 | 0.0964 | 0.0997 | 0.967 | -0.1068 |
| 0.50 | 0.0956 | 0.0994 | 0.962 | -0.1056 |
| 1.00 | 0.0939 | 0.0992 | 0.947 | -0.1084 |
| 1.50 | 0.0923 | 0.0994 | 0.928 | -0.1144 |

## Can it actually be traded

| capital | unit/1beta target | 1x beta executable | capital for one lot at 1 beta |
| --- | --- | --- | --- |
| 1,000,000 | 11.24x | no | 11,244,036 |
| 3,000,000 | 3.75x | no | 11,244,036 |
| 5,000,000 | 2.25x | yes | 11,244,036 |
| 10,000,000 | 1.12x | yes | 11,244,036 |
| 20,000,000 | 0.56x | yes | 11,244,036 |

## Verdict

**UNEXECUTABLE_AT_THIS_SIZE.** One IH lot is 11.24x the short beta asks for at 1,000,000 CNY, so the only tradeable version of this hedge is an oversized short, not a hedge.

