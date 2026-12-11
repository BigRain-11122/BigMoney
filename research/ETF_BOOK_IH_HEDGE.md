# IH as a hedge for the ETF book

Cutoff 2026-12-10 | book bars 1606 (2020-01-06..2026-12-10) | IH IH, one lot 844380 CNY.

## What the hedge would have to be

| reading | value |
| --- | --- |
| book beta to IH | 0.0746 |
| correlation | 0.142 |
| share of book variance an index hedge could remove | 2.0% |
| splice days dropped | 85 |

## Same beta on the days that hurt

| slice | n | beta | corr |
| --- | --- | --- | --- |
| book_down | 712 | 0.0771 | 0.199 |
| book_up | 894 | 0.0267 | 0.072 |
| ih_le_-1 | 236 | 0.3124 | 0.424 |
| ih_le_-2 | 52 | 0.6035 | 0.751 |

## A correctly sized short, at several multiples of beta

| k (x beta) | mean/yr | vol | sharpe | maxdd |
| --- | --- | --- | --- | --- |
| 0.00 | 0.0969 | 0.1002 | 0.967 | -0.1079 |
| 0.25 | 0.0961 | 0.0997 | 0.963 | -0.1068 |
| 0.50 | 0.0952 | 0.0994 | 0.958 | -0.1056 |
| 1.00 | 0.0936 | 0.0991 | 0.944 | -0.1084 |
| 1.50 | 0.0919 | 0.0994 | 0.924 | -0.1144 |

## Can it actually be traded

| capital | unit/1beta target | 1x beta executable | capital for one lot at 1 beta |
| --- | --- | --- | --- |
| 1,000,000 | 11.32x | no | 11,315,759 |
| 3,000,000 | 3.77x | no | 11,315,759 |
| 5,000,000 | 2.26x | yes | 11,315,759 |
| 10,000,000 | 1.13x | yes | 11,315,759 |
| 20,000,000 | 0.57x | yes | 11,315,759 |

## Verdict

**UNEXECUTABLE_AT_THIS_SIZE.** One IH lot is 11.32x the short beta asks for at 1,000,000 CNY, so the only tradeable version of this hedge is an oversized short, not a hedge.

