# The tail beta, with an interval

Cutoff 2026-11-30 | 1598 bar pairs (2020-01-06..2026-11-30) | 2000 resamples of 21-bar blocks, seed 20261115.

Unconditional beta 0.0747 (corr 0.142).

| slice | n | beta | 90% interval | share of draws above the average beta |
| --- | --- | --- | --- | --- |
| ih_le_-1 | 236 | 0.3124 | [0.0195, 0.5002] | 90% |
| ih_le_-2 | 52 | 0.6035 | [0.1257, 0.8181] | 97% |

## The correctly sized short (k = 1 x beta)

| reading | point | 90% interval |
| --- | --- | --- |
| sharpe change | -0.0244 | [-0.0972, +0.0682] |
| vol change | -0.0010 | [-0.0030, -0.0002] |
| maxdd change | -0.0005 | [-0.0071, +0.0275] |

## Verdict

- tail: **TAIL_BETA_IS_REAL**
- hedge: **HEDGE_NOT_MEASURABLE**

尾部 beta 0.603 建在 52 天上，90% 的抽样区间是 [0.126, 0.818]；按 beta 精确对冲的夏普变化 -0.024，区间 [-0.097, +0.068]。

