# IH as a hedge for the ETF book

Cutoff 2026-11-27 | book bars 1597 (2020-01-06..2026-11-27) | IH IH, one lot 850920 CNY.

## What the hedge would have to be

| reading | value |
| --- | --- |
| book beta to IH | 0.0749 |
| correlation | 0.142 |
| share of book variance an index hedge could remove | 2.0% |
| splice days dropped | 85 |

## Same beta on the days that hurt

| slice | n | beta | corr |
| --- | --- | --- | --- |
| book_down | 710 | 0.0797 | 0.204 |
| book_up | 887 | 0.0276 | 0.074 |
| ih_le_-1 | 236 | 0.3162 | 0.426 |
| ih_le_-2 | 52 | 0.6126 | 0.752 |

## A correctly sized short, at several multiples of beta

| k (x beta) | mean/yr | vol | sharpe | maxdd |
| --- | --- | --- | --- | --- |
| 0.00 | 0.0912 | 0.1008 | 0.905 | -0.1115 |
| 0.25 | 0.0903 | 0.1003 | 0.900 | -0.1103 |
| 0.50 | 0.0894 | 0.1000 | 0.894 | -0.1092 |
| 1.00 | 0.0877 | 0.0997 | 0.879 | -0.1121 |
| 1.50 | 0.0860 | 0.1000 | 0.860 | -0.1180 |

## Can it actually be traded

| capital | unit/1beta target | 1x beta executable | capital for one lot at 1 beta |
| --- | --- | --- | --- |
| 1,000,000 | 11.36x | no | 11,363,672 |
| 3,000,000 | 3.79x | no | 11,363,672 |
| 5,000,000 | 2.27x | yes | 11,363,672 |
| 10,000,000 | 1.14x | yes | 11,363,672 |
| 20,000,000 | 0.57x | yes | 11,363,672 |

## Verdict

**UNEXECUTABLE_AT_THIS_SIZE.** One IH lot is 11.36x the short beta asks for at 1,000,000 CNY, so the only tradeable version of this hedge is an oversized short, not a hedge.

