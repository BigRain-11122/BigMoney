# IH as a hedge for the ETF book

Cutoff 2026-12-11 | book bars 1607 (2020-01-06..2026-12-11) | IH IH, one lot 811920 CNY.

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
| book_down | 713 | 0.0769 | 0.199 |
| book_up | 894 | 0.0267 | 0.072 |
| ih_le_-1 | 236 | 0.3124 | 0.424 |
| ih_le_-2 | 52 | 0.6035 | 0.751 |

## A correctly sized short, at several multiples of beta

| k (x beta) | mean/yr | vol | sharpe | maxdd |
| --- | --- | --- | --- | --- |
| 0.00 | 0.0966 | 0.1001 | 0.964 | -0.1079 |
| 0.25 | 0.0958 | 0.0997 | 0.961 | -0.1068 |
| 0.50 | 0.0949 | 0.0994 | 0.955 | -0.1056 |
| 1.00 | 0.0933 | 0.0991 | 0.942 | -0.1084 |
| 1.50 | 0.0917 | 0.0994 | 0.923 | -0.1144 |

## Can it actually be traded

| capital | unit/1beta target | 1x beta executable | capital for one lot at 1 beta |
| --- | --- | --- | --- |
| 1,000,000 | 10.87x | no | 10,873,663 |
| 3,000,000 | 3.62x | no | 10,873,663 |
| 5,000,000 | 2.17x | yes | 10,873,663 |
| 10,000,000 | 1.09x | yes | 10,873,663 |
| 20,000,000 | 0.54x | yes | 10,873,663 |

## Verdict

**UNEXECUTABLE_AT_THIS_SIZE.** One IH lot is 10.87x the short beta asks for at 1,000,000 CNY, so the only tradeable version of this hedge is an oversized short, not a hedge.

