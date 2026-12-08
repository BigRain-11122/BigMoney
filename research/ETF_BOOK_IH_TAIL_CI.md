# The tail beta, with an interval

Cutoff 2026-12-07 | 1603 bar pairs (2020-01-06..2026-12-07) | 2000 resamples of 21-bar blocks, seed 20261115.

Unconditional beta 0.0746 (corr 0.142).

| slice | n | beta | 90% interval | share of draws above the average beta |
| --- | --- | --- | --- | --- |
| ih_le_-1 | 236 | 0.3124 | [0.0181, 0.5045] | 89% |
| ih_le_-2 | 52 | 0.6035 | [0.1069, 0.8263] | 96% |

## The correctly sized short (k = 1 x beta)

| reading | point | 90% interval |
| --- | --- | --- |
| sharpe change | -0.0234 | [-0.1022, +0.0654] |
| vol change | -0.0010 | [-0.0030, -0.0002] |
| maxdd change | -0.0005 | [-0.0063, +0.0285] |

## Verdict

- tail: **TAIL_BETA_IS_REAL**
- hedge: **HEDGE_NOT_MEASURABLE**

尾部 beta 0.603 建在 52 天上，90% 的抽样区间是 [0.107, 0.826]；按 beta 精确对冲的夏普变化 -0.023，区间 [-0.102, +0.065]。

