# The tail beta, with an interval

Cutoff 2026-12-04 | 1602 bar pairs (2020-01-06..2026-12-04) | 2000 resamples of 21-bar blocks, seed 20261115.

Unconditional beta 0.0747 (corr 0.142).

| slice | n | beta | 90% interval | share of draws above the average beta |
| --- | --- | --- | --- | --- |
| ih_le_-1 | 236 | 0.3124 | [0.0252, 0.5099] | 90% |
| ih_le_-2 | 52 | 0.6035 | [0.1220, 0.8225] | 97% |

## The correctly sized short (k = 1 x beta)

| reading | point | 90% interval |
| --- | --- | --- |
| sharpe change | -0.0231 | [-0.0997, +0.0666] |
| vol change | -0.0010 | [-0.0030, -0.0002] |
| maxdd change | -0.0005 | [-0.0060, +0.0286] |

## Verdict

- tail: **TAIL_BETA_IS_REAL**
- hedge: **HEDGE_NOT_MEASURABLE**

尾部 beta 0.603 建在 52 天上，90% 的抽样区间是 [0.122, 0.822]；按 beta 精确对冲的夏普变化 -0.023，区间 [-0.100, +0.067]。

