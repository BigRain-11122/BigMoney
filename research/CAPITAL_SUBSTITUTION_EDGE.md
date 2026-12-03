# Carry vs ETF: how far the verdict is from turning

Auto-rendered by scripts/capital_substitution_edge.py -- do not hand-edit the block.

<!-- EDGE:BEGIN -->
cutoff: 2026-12-01
upstream face generated: 2026-12-02T11:02:02+08:00
ETF book Sharpe: 1.1270   tie band: 0.05

| product | word | gap | to CARRY_BETTER | to ETF_BETTER |
|---|---|---|---|---|
| IC | TIED | +0.0486 | -0.0014 Sharpe / 1.03 bp | -0.0986 Sharpe / 72.66 bp |
| IM | CARRY_BETTER | +0.2280 | -0.0000 Sharpe / 0.00 bp | -0.2780 Sharpe / 206.94 bp |

## What moved since the previous committed face

previous: e70a01fd38 (cutoff 2026-11-30)

| scope | field | prev | now | delta |
|---|---|---|---|---|
| etf_book | cagr_pct | 11.37 | 11.450000000000001 | +0.080000 |
| etf_book | sharpe | 1.121 | 1.127 | +0.006000 |
| IC | per_yuan_verdict | CARRY_BETTER | TIED |  |
| IC | sharpe_on_capital | 1.1749 | 1.1756 | +0.000700 |
| IC | return_per_yuan_pct | 9.399 | 9.405 | +0.006000 |
| IC | net_carry_pct_of_notional | 4.15 | 4.159 | +0.009000 |
| IC | funding_rung_cny | 1175169.62 | 1174471.62 | -698.000000 |
| IM | sharpe_on_capital | 1.3522 | 1.355 | +0.002800 |
| IM | return_per_yuan_pct | 10.817 | 10.84 | +0.023000 |
| IM | net_carry_pct_of_notional | 5.982 | 6.005 | +0.023000 |
| IM | funding_rung_cny | 1170495.38 | 1168074.0 | -2421.380000 |

## Verdict changes in committed history

the worktree face is the word in the table above; this section reads only committed versions, so its newest entry is the last committed word, not today's.

- IC: newest committed CARRY_BETTER, 2 change(s) in 9 version(s), 1 inside one cutoff
  - 2026-11-30: CARRY_BETTER -> TIED (2026-11-30 -> 2026-11-30) [same cutoff]
  - 2026-11-26: TIED -> CARRY_BETTER (2026-11-30 -> 2026-11-26)
- IM: newest committed CARRY_BETTER, 0 change(s) in 9 version(s), 0 inside one cutoff

<!-- EDGE:END -->
