# The tail beta, with an interval

Cutoff 2026-12-03 | 1601 bar pairs (2020-01-06..2026-12-03) | 2000 resamples of 21-bar blocks, seed 20261115.

Unconditional beta 0.0747 (corr 0.142).

| slice | n | beta | 90% interval | share of draws above the average beta |
| --- | --- | --- | --- | --- |
| ih_le_-1 | 236 | 0.3124 | [0.0172, 0.5027] | 90% |
| ih_le_-2 | 52 | 0.6035 | [0.1080, 0.8179] | 96% |

## The correctly sized short (k = 1 x beta)

| reading | point | 90% interval |
| --- | --- | --- |
| sharpe change | -0.0236 | [-0.0996, +0.0665] |
| vol change | -0.0010 | [-0.0030, -0.0002] |
| maxdd change | -0.0005 | [-0.0057, +0.0279] |

## Verdict

- tail: **TAIL_BETA_IS_REAL**
- hedge: **HEDGE_NOT_MEASURABLE**

尾部 beta 0.603 建在 52 天上，90% 的抽样区间是 [0.108, 0.818]；按 beta 精确对冲的夏普变化 -0.024，区间 [-0.100, +0.067]。

