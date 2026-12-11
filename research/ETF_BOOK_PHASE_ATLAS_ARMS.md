# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-10）

同日基线网格：格间 spread 4.79pp，格内 band 中位 6.72pp。

**面板一致性：MIXED_WORLDS** — 11 faces priced 2 different panels (419f29d5, 432dfe8c): per-cell deltas across worlds are world differences, not rule effects

（判词不发布：本表的每个 Δ 都是「同一格、臂减基线」，跨面板相减得到的是世界差，不是规则效应。标签原文保留在 `verdict_if_coherent`；把臂重建到同一面板后自动恢复。）

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +12.04pp | +8.12pp | -3.930pp | 3.90pp | 跌 |
| 3 | 20 | +9.56pp | +7.34pp | -2.220pp | 7.17pp | 跌 |
| 3 | 40 | +7.19pp | +5.99pp | -1.200pp | 11.10pp | 跌 |
| 5 | 10 | +12.38pp | +8.61pp | -3.775pp | 3.24pp | 跌 |
| 5 | 20 | +9.88pp | +7.72pp | -2.160pp | 6.71pp | 跌 |
| 5 | 40 | +8.16pp | +7.08pp | -1.075pp | 9.40pp | 跌 |
| 8 | 10 | +12.77pp | +9.12pp | -3.645pp | 2.96pp | 跌 |
| 8 | 20 | +10.62pp | +8.53pp | -2.095pp | 6.34pp | 跌 |
| 8 | 40 | +8.18pp | +7.09pp | -1.085pp | 8.47pp | 跌 |
| 12 | 10 | +12.17pp | +8.82pp | -3.350pp | 2.39pp | 跌 |
| 12 | 20 | +9.95pp | +8.05pp | -1.900pp | 7.36pp | 跌 |
| 12 | 40 | +7.56pp | +6.52pp | -1.040pp | 6.78pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -27.48pp, median -2.128pp on the extra 15bp/side
- rising cells 0/12 (2 allowed), 0 of them beyond their own band
- the cells that do not fall stay inside their own band, and the family drains: no cell's wobble reads as a gain

## buffer_k05 — **NOT-SEPARABLE**

buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.66pp | +10.69pp | -0.020pp | 4.94pp |
| 3 | 20 | +8.71pp | +8.82pp | -0.105pp | 7.25pp |
| 3 | 40 | +6.94pp | +6.73pp | +0.210pp | 11.56pp |
| 5 | 10 | +11.45pp | +11.13pp | +0.310pp | 3.13pp |
| 5 | 20 | +9.02pp | +9.08pp | -0.065pp | 6.36pp |
| 5 | 40 | +7.92pp | +7.73pp | +0.185pp | 9.47pp |
| 8 | 10 | +11.58pp | +11.52pp | +0.065pp | 2.94pp |
| 8 | 20 | +9.69pp | +9.92pp | -0.235pp | 5.82pp |
| 8 | 40 | +7.62pp | +7.82pp | -0.205pp | 8.03pp |
| 12 | 10 | +11.12pp | +10.96pp | +0.165pp | 2.00pp |
| 12 | 20 | +9.27pp | +9.24pp | +0.030pp | 6.89pp |
| 12 | 40 | +7.44pp | +7.22pp | +0.215pp | 6.76pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.048pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.04pp | +10.69pp | +1.360pp | 3.90pp |
| 3 | 20 | +9.56pp | +8.82pp | +0.740pp | 7.17pp |
| 3 | 40 | +7.19pp | +6.73pp | +0.460pp | 11.10pp |
| 5 | 10 | +12.38pp | +11.13pp | +1.250pp | 3.24pp |
| 5 | 20 | +9.88pp | +9.08pp | +0.805pp | 6.71pp |
| 5 | 40 | +8.16pp | +7.73pp | +0.430pp | 9.40pp |
| 8 | 10 | +12.77pp | +11.52pp | +1.255pp | 2.96pp |
| 8 | 20 | +10.62pp | +9.92pp | +0.705pp | 6.34pp |
| 8 | 40 | +8.18pp | +7.82pp | +0.360pp | 8.47pp |
| 12 | 10 | +12.17pp | +10.96pp | +1.210pp | 2.39pp |
| 12 | 20 | +9.95pp | +9.24pp | +0.710pp | 7.36pp |
| 12 | 40 | +7.56pp | +7.22pp | +0.335pp | 6.78pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.725pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 419f29d5

## cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.12pp | +10.69pp | -2.570pp | 3.66pp |
| 3 | 20 | +7.34pp | +8.82pp | -1.480pp | 7.06pp |
| 3 | 40 | +5.99pp | +6.73pp | -0.740pp | 11.10pp |
| 5 | 10 | +8.61pp | +11.13pp | -2.525pp | 3.07pp |
| 5 | 20 | +7.72pp | +9.08pp | -1.355pp | 6.59pp |
| 5 | 40 | +7.08pp | +7.73pp | -0.645pp | 9.30pp |
| 8 | 10 | +9.12pp | +11.52pp | -2.390pp | 2.80pp |
| 8 | 20 | +8.53pp | +9.92pp | -1.390pp | 6.28pp |
| 8 | 40 | +7.09pp | +7.82pp | -0.725pp | 8.33pp |
| 12 | 10 | +8.82pp | +10.96pp | -2.140pp | 2.32pp |
| 12 | 20 | +8.05pp | +9.24pp | -1.190pp | 7.27pp |
| 12 | 40 | +6.52pp | +7.22pp | -0.705pp | 6.72pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.373pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 419f29d5

## cost40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +3.07pp | +10.69pp | -7.615pp | 3.38pp |
| 3 | 20 | +4.44pp | +8.82pp | -4.380pp | 6.94pp |
| 3 | 40 | +4.41pp | +6.73pp | -2.320pp | 11.10pp |
| 5 | 10 | +3.77pp | +11.13pp | -7.365pp | 2.87pp |
| 5 | 20 | +4.91pp | +9.08pp | -4.175pp | 6.43pp |
| 5 | 40 | +5.67pp | +7.73pp | -2.060pp | 9.16pp |
| 8 | 10 | +4.44pp | +11.52pp | -7.075pp | 2.62pp |
| 8 | 20 | +5.79pp | +9.92pp | -4.130pp | 6.22pp |
| 8 | 40 | +5.67pp | +7.82pp | -2.155pp | 8.13pp |
| 12 | 10 | +4.50pp | +10.96pp | -6.455pp | 2.30pp |
| 12 | 20 | +5.55pp | +9.24pp | -3.685pp | 7.13pp |
| 12 | 40 | +5.16pp | +7.22pp | -2.070pp | 6.64pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.152pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 419f29d5

## buffer_k10 — **NOT-SEPARABLE**

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.80pp | +10.69pp | +0.120pp | 3.98pp |
| 3 | 20 | +8.83pp | +8.82pp | +0.010pp | 7.66pp |
| 3 | 40 | +6.54pp | +6.73pp | -0.190pp | 11.71pp |
| 5 | 10 | +11.91pp | +11.13pp | +0.780pp | 3.51pp |
| 5 | 20 | +9.16pp | +9.08pp | +0.080pp | 6.22pp |
| 5 | 40 | +7.78pp | +7.73pp | +0.050pp | 9.63pp |
| 8 | 10 | +12.05pp | +11.52pp | +0.540pp | 2.53pp |
| 8 | 20 | +10.03pp | +9.92pp | +0.110pp | 6.11pp |
| 8 | 40 | +7.68pp | +7.82pp | -0.135pp | 8.06pp |
| 12 | 10 | +10.93pp | +10.96pp | -0.030pp | 2.65pp |
| 12 | 20 | +9.46pp | +9.24pp | +0.225pp | 6.66pp |
| 12 | 40 | +7.57pp | +7.22pp | +0.345pp | 6.84pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.095pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k20 — **NOT-SEPARABLE**

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.68pp | +10.69pp | +0.995pp | 4.31pp |
| 3 | 20 | +9.52pp | +8.82pp | +0.695pp | 7.16pp |
| 3 | 40 | +6.54pp | +6.73pp | -0.185pp | 11.92pp |
| 5 | 10 | +11.83pp | +11.13pp | +0.695pp | 3.71pp |
| 5 | 20 | +9.52pp | +9.08pp | +0.435pp | 6.26pp |
| 5 | 40 | +7.76pp | +7.73pp | +0.035pp | 10.79pp |
| 8 | 10 | +11.66pp | +11.52pp | +0.150pp | 2.16pp |
| 8 | 20 | +9.76pp | +9.92pp | -0.160pp | 6.49pp |
| 8 | 40 | +7.99pp | +7.82pp | +0.170pp | 8.01pp |
| 12 | 10 | +11.09pp | +10.96pp | +0.125pp | 2.86pp |
| 12 | 20 | +9.40pp | +9.24pp | +0.160pp | 5.76pp |
| 12 | 40 | +7.57pp | +7.22pp | +0.340pp | 7.04pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.165pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k02 — **NOT-SEPARABLE**

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.62pp | +10.69pp | -0.065pp | 4.55pp |
| 3 | 20 | +8.69pp | +8.82pp | -0.130pp | 7.18pp |
| 3 | 40 | +6.92pp | +6.73pp | +0.185pp | 11.02pp |
| 5 | 10 | +11.22pp | +11.13pp | +0.085pp | 3.14pp |
| 5 | 20 | +9.05pp | +9.08pp | -0.030pp | 6.58pp |
| 5 | 40 | +7.72pp | +7.73pp | -0.010pp | 9.61pp |
| 8 | 10 | +11.47pp | +11.52pp | -0.040pp | 2.89pp |
| 8 | 20 | +9.94pp | +9.92pp | +0.020pp | 5.96pp |
| 8 | 40 | +7.81pp | +7.82pp | -0.010pp | 7.97pp |
| 12 | 10 | +11.12pp | +10.96pp | +0.155pp | 2.19pp |
| 12 | 20 | +9.19pp | +9.24pp | -0.050pp | 7.28pp |
| 12 | 40 | +7.29pp | +7.22pp | +0.060pp | 6.78pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.010pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k40 — **NOT-SEPARABLE**

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.06pp | +10.69pp | +1.380pp | 3.71pp |
| 3 | 20 | +9.42pp | +8.82pp | +0.600pp | 7.00pp |
| 3 | 40 | +6.12pp | +6.73pp | -0.610pp | 11.88pp |
| 5 | 10 | +12.21pp | +11.13pp | +1.080pp | 4.21pp |
| 5 | 20 | +9.99pp | +9.08pp | +0.910pp | 6.29pp |
| 5 | 40 | +8.01pp | +7.73pp | +0.280pp | 11.09pp |
| 8 | 10 | +11.65pp | +11.52pp | +0.135pp | 2.51pp |
| 8 | 20 | +9.63pp | +9.92pp | -0.285pp | 6.13pp |
| 8 | 40 | +8.32pp | +7.82pp | +0.500pp | 8.86pp |
| 12 | 10 | +11.31pp | +10.96pp | +0.350pp | 2.83pp |
| 12 | 20 | +9.90pp | +9.24pp | +0.660pp | 5.48pp |
| 12 | 40 | +8.26pp | +7.22pp | +1.030pp | 7.93pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.550pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k05_cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.12pp | +10.69pp | -2.565pp | 4.62pp |
| 3 | 20 | +7.33pp | +8.82pp | -1.490pp | 7.16pp |
| 3 | 40 | +6.12pp | +6.73pp | -0.610pp | 11.60pp |
| 5 | 10 | +8.93pp | +11.13pp | -2.205pp | 2.95pp |
| 5 | 20 | +7.71pp | +9.08pp | -1.375pp | 6.23pp |
| 5 | 40 | +7.22pp | +7.73pp | -0.510pp | 9.45pp |
| 8 | 10 | +9.29pp | +11.52pp | -2.230pp | 2.90pp |
| 8 | 20 | +8.37pp | +9.92pp | -1.550pp | 5.70pp |
| 8 | 40 | +6.85pp | +7.82pp | -0.970pp | 8.10pp |
| 12 | 10 | +9.09pp | +10.96pp | -1.870pp | 1.89pp |
| 12 | 20 | +8.10pp | +9.24pp | -1.145pp | 6.74pp |
| 12 | 40 | +6.81pp | +7.22pp | -0.415pp | 6.76pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.433pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 419f29d5

## cost0 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.38pp | +10.69pp | +2.700pp | 3.98pp |
| 3 | 20 | +10.31pp | +8.82pp | +1.495pp | 7.23pp |
| 3 | 40 | +7.58pp | +6.73pp | +0.845pp | 11.11pp |
| 5 | 10 | +13.71pp | +11.13pp | +2.575pp | 3.30pp |
| 5 | 20 | +10.62pp | +9.08pp | +1.535pp | 6.75pp |
| 5 | 40 | +8.52pp | +7.73pp | +0.785pp | 9.44pp |
| 8 | 10 | +14.01pp | +11.52pp | +2.495pp | 3.01pp |
| 8 | 20 | +11.33pp | +9.92pp | +1.410pp | 6.36pp |
| 8 | 40 | +8.54pp | +7.82pp | +0.720pp | 8.52pp |
| 12 | 10 | +13.30pp | +10.96pp | +2.340pp | 2.43pp |
| 12 | 20 | +10.59pp | +9.24pp | +1.350pp | 7.40pp |
| 12 | 40 | +7.91pp | +7.22pp | +0.680pp | 6.80pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.453pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 419f29d5

