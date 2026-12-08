# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-07）

同日基线网格：格间 spread 4.86pp，格内 band 中位 6.69pp。

**面板一致性：MIXED_WORLDS** — 11 faces priced 3 different panels (88a32646, c706a3f3, d271aab6): per-cell deltas across worlds are world differences, not rule effects

（判词不发布：本表的每个 Δ 都是「同一格、臂减基线」，跨面板相减得到的是世界差，不是规则效应。标签原文保留在 `verdict_if_coherent`；把臂重建到同一面板后自动恢复。）

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +11.85pp | +7.92pp | -3.930pp | 4.22pp | 跌 |
| 3 | 20 | +9.56pp | +7.33pp | -2.225pp | 7.40pp | 跌 |
| 3 | 40 | +7.05pp | +5.92pp | -1.135pp | 10.83pp | 跌 |
| 5 | 10 | +12.33pp | +8.59pp | -3.745pp | 3.17pp | 跌 |
| 5 | 20 | +9.74pp | +7.59pp | -2.150pp | 6.88pp | 跌 |
| 5 | 40 | +8.02pp | +6.93pp | -1.090pp | 9.19pp | 跌 |
| 8 | 10 | +12.77pp | +9.13pp | -3.640pp | 3.07pp | 跌 |
| 8 | 20 | +10.64pp | +8.54pp | -2.100pp | 6.26pp | 跌 |
| 8 | 40 | +8.16pp | +7.08pp | -1.080pp | 8.11pp | 跌 |
| 12 | 10 | +12.06pp | +8.77pp | -3.295pp | 2.46pp | 跌 |
| 12 | 20 | +9.80pp | +7.91pp | -1.900pp | 7.63pp | 跌 |
| 12 | 40 | +7.61pp | +6.57pp | -1.040pp | 6.69pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -27.33pp, median -2.125pp on the extra 15bp/side
- rising cells 0/12 (2 allowed), 0 of them beyond their own band
- the cells that do not fall stay inside their own band, and the family drains: no cell's wobble reads as a gain

## buffer_k05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.52pp | +10.53pp | -0.015pp | 4.96pp |
| 3 | 20 | +8.59pp | +8.74pp | -0.150pp | 7.17pp |
| 3 | 40 | +6.83pp | +6.62pp | +0.200pp | 11.46pp |
| 5 | 10 | +11.31pp | +11.02pp | +0.290pp | 3.08pp |
| 5 | 20 | +8.93pp | +9.01pp | -0.075pp | 6.38pp |
| 5 | 40 | +7.79pp | +7.61pp | +0.185pp | 9.46pp |
| 8 | 10 | +11.52pp | +11.48pp | +0.030pp | 3.06pp |
| 8 | 20 | +9.59pp | +9.81pp | -0.225pp | 5.78pp |
| 8 | 40 | +7.51pp | +7.71pp | -0.200pp | 8.02pp |
| 12 | 10 | +11.14pp | +10.97pp | +0.170pp | 1.95pp |
| 12 | 20 | +9.17pp | +9.16pp | +0.010pp | 6.80pp |
| 12 | 40 | +7.41pp | +7.14pp | +0.270pp | 6.73pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.020pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced d271aab6, the baseline c706a3f3

## cost05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.85pp | +10.53pp | +1.315pp | 4.22pp |
| 3 | 20 | +9.56pp | +8.74pp | +0.820pp | 7.40pp |
| 3 | 40 | +7.05pp | +6.62pp | +0.425pp | 10.83pp |
| 5 | 10 | +12.33pp | +11.02pp | +1.310pp | 3.17pp |
| 5 | 20 | +9.74pp | +9.01pp | +0.735pp | 6.88pp |
| 5 | 40 | +8.02pp | +7.61pp | +0.410pp | 9.19pp |
| 8 | 10 | +12.77pp | +11.48pp | +1.285pp | 3.07pp |
| 8 | 20 | +10.64pp | +9.81pp | +0.830pp | 6.26pp |
| 8 | 40 | +8.16pp | +7.71pp | +0.450pp | 8.11pp |
| 12 | 10 | +12.06pp | +10.97pp | +1.085pp | 2.46pp |
| 12 | 20 | +9.80pp | +9.16pp | +0.645pp | 7.63pp |
| 12 | 40 | +7.61pp | +7.14pp | +0.470pp | 6.69pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.777pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 88a32646, the baseline c706a3f3

## cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +7.92pp | +10.53pp | -2.615pp | 3.95pp |
| 3 | 20 | +7.33pp | +8.74pp | -1.405pp | 7.22pp |
| 3 | 40 | +5.92pp | +6.62pp | -0.710pp | 10.83pp |
| 5 | 10 | +8.59pp | +11.02pp | -2.435pp | 2.95pp |
| 5 | 20 | +7.59pp | +9.01pp | -1.415pp | 6.74pp |
| 5 | 40 | +6.93pp | +7.61pp | -0.680pp | 9.08pp |
| 8 | 10 | +9.13pp | +11.48pp | -2.355pp | 2.91pp |
| 8 | 20 | +8.54pp | +9.81pp | -1.270pp | 6.20pp |
| 8 | 40 | +7.08pp | +7.71pp | -0.630pp | 7.97pp |
| 12 | 10 | +8.77pp | +10.97pp | -2.210pp | 2.36pp |
| 12 | 20 | +7.91pp | +9.16pp | -1.255pp | 7.53pp |
| 12 | 40 | +6.57pp | +7.14pp | -0.570pp | 6.63pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.337pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 88a32646, the baseline c706a3f3

## cost40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +2.87pp | +10.53pp | -7.660pp | 3.63pp |
| 3 | 20 | +4.43pp | +8.74pp | -4.310pp | 6.99pp |
| 3 | 40 | +4.41pp | +6.62pp | -2.220pp | 10.83pp |
| 5 | 10 | +3.75pp | +11.02pp | -7.275pp | 2.71pp |
| 5 | 20 | +4.79pp | +9.01pp | -4.215pp | 6.57pp |
| 5 | 40 | +5.50pp | +7.61pp | -2.115pp | 8.95pp |
| 8 | 10 | +4.46pp | +11.48pp | -7.025pp | 2.71pp |
| 8 | 20 | +5.80pp | +9.81pp | -4.015pp | 6.14pp |
| 8 | 40 | +5.65pp | +7.71pp | -2.065pp | 7.78pp |
| 12 | 10 | +4.49pp | +10.97pp | -6.485pp | 2.27pp |
| 12 | 20 | +5.41pp | +9.16pp | -3.750pp | 7.39pp |
| 12 | 40 | +5.21pp | +7.14pp | -1.935pp | 6.54pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.115pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 88a32646, the baseline c706a3f3

## buffer_k10 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.67pp | +10.53pp | +0.140pp | 4.05pp |
| 3 | 20 | +8.73pp | +8.74pp | -0.010pp | 7.76pp |
| 3 | 40 | +6.43pp | +6.62pp | -0.190pp | 11.59pp |
| 5 | 10 | +11.89pp | +11.02pp | +0.875pp | 3.46pp |
| 5 | 20 | +9.06pp | +9.01pp | +0.060pp | 6.25pp |
| 5 | 40 | +7.67pp | +7.61pp | +0.055pp | 9.61pp |
| 8 | 10 | +11.96pp | +11.48pp | +0.470pp | 2.56pp |
| 8 | 20 | +9.93pp | +9.81pp | +0.115pp | 5.94pp |
| 8 | 40 | +7.58pp | +7.71pp | -0.130pp | 8.04pp |
| 12 | 10 | +10.96pp | +10.97pp | -0.020pp | 2.62pp |
| 12 | 20 | +9.37pp | +9.16pp | +0.210pp | 6.57pp |
| 12 | 40 | +7.57pp | +7.14pp | +0.425pp | 6.89pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.087pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced d271aab6, the baseline c706a3f3

## buffer_k20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.66pp | +10.53pp | +1.135pp | 4.33pp |
| 3 | 20 | +9.41pp | +8.74pp | +0.675pp | 7.27pp |
| 3 | 40 | +6.49pp | +6.62pp | -0.135pp | 11.96pp |
| 5 | 10 | +11.69pp | +11.02pp | +0.665pp | 3.73pp |
| 5 | 20 | +9.47pp | +9.01pp | +0.465pp | 6.29pp |
| 5 | 40 | +7.67pp | +7.61pp | +0.065pp | 10.76pp |
| 8 | 10 | +11.57pp | +11.48pp | +0.090pp | 2.11pp |
| 8 | 20 | +9.71pp | +9.81pp | -0.105pp | 6.36pp |
| 8 | 40 | +7.91pp | +7.71pp | +0.190pp | 7.99pp |
| 12 | 10 | +11.07pp | +10.97pp | +0.095pp | 2.80pp |
| 12 | 20 | +9.35pp | +9.16pp | +0.185pp | 5.76pp |
| 12 | 40 | +7.58pp | +7.14pp | +0.445pp | 7.08pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.188pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced d271aab6, the baseline c706a3f3

## buffer_k02 — **NOT-SEPARABLE**

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.43pp | +10.53pp | -0.105pp | 4.51pp |
| 3 | 20 | +8.57pp | +8.74pp | -0.170pp | 7.24pp |
| 3 | 40 | +6.79pp | +6.62pp | +0.165pp | 10.92pp |
| 5 | 10 | +11.11pp | +11.02pp | +0.085pp | 3.10pp |
| 5 | 20 | +8.96pp | +9.01pp | -0.040pp | 6.62pp |
| 5 | 40 | +7.60pp | +7.61pp | -0.010pp | 9.58pp |
| 8 | 10 | +11.44pp | +11.48pp | -0.045pp | 2.99pp |
| 8 | 20 | +9.84pp | +9.81pp | +0.020pp | 5.80pp |
| 8 | 40 | +7.71pp | +7.71pp | -0.010pp | 7.91pp |
| 12 | 10 | +11.08pp | +10.97pp | +0.105pp | 2.13pp |
| 12 | 20 | +9.10pp | +9.16pp | -0.060pp | 7.18pp |
| 12 | 40 | +7.26pp | +7.14pp | +0.125pp | 6.76pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.010pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.99pp | +10.53pp | +1.460pp | 3.58pp |
| 3 | 20 | +9.47pp | +8.74pp | +0.730pp | 6.77pp |
| 3 | 40 | +6.15pp | +6.62pp | -0.475pp | 11.82pp |
| 5 | 10 | +12.15pp | +11.02pp | +1.135pp | 4.24pp |
| 5 | 20 | +10.04pp | +9.01pp | +1.040pp | 6.26pp |
| 5 | 40 | +8.00pp | +7.61pp | +0.390pp | 11.03pp |
| 8 | 10 | +11.64pp | +11.48pp | +0.160pp | 2.57pp |
| 8 | 20 | +9.71pp | +9.81pp | -0.105pp | 6.24pp |
| 8 | 40 | +8.38pp | +7.71pp | +0.665pp | 8.70pp |
| 12 | 10 | +11.27pp | +10.97pp | +0.295pp | 2.95pp |
| 12 | 20 | +9.87pp | +9.16pp | +0.710pp | 5.49pp |
| 12 | 40 | +8.32pp | +7.14pp | +1.180pp | 7.88pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.688pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 88a32646, the baseline c706a3f3

## buffer_k05_cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.07pp | +10.53pp | -2.460pp | 4.97pp |
| 3 | 20 | +7.28pp | +8.74pp | -1.460pp | 7.15pp |
| 3 | 40 | +6.09pp | +6.62pp | -0.535pp | 11.33pp |
| 5 | 10 | +8.97pp | +11.02pp | -2.050pp | 3.07pp |
| 5 | 20 | +7.55pp | +9.01pp | -1.455pp | 6.40pp |
| 5 | 40 | +7.17pp | +7.61pp | -0.445pp | 9.33pp |
| 8 | 10 | +9.28pp | +11.48pp | -2.210pp | 2.96pp |
| 8 | 20 | +8.34pp | +9.81pp | -1.475pp | 5.74pp |
| 8 | 40 | +6.93pp | +7.71pp | -0.780pp | 7.85pp |
| 12 | 10 | +9.01pp | +10.97pp | -1.970pp | 1.94pp |
| 12 | 20 | +8.04pp | +9.16pp | -1.115pp | 6.94pp |
| 12 | 40 | +6.82pp | +7.14pp | -0.320pp | 6.61pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.458pp (floor -0.05pp)
- resolvable share 0.083 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 88a32646, the baseline c706a3f3

## cost0 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.21pp | +10.53pp | +2.675pp | 4.31pp |
| 3 | 20 | +10.31pp | +8.74pp | +1.575pp | 7.46pp |
| 3 | 40 | +7.43pp | +6.62pp | +0.805pp | 10.82pp |
| 5 | 10 | +13.62pp | +11.02pp | +2.600pp | 3.25pp |
| 5 | 20 | +10.46pp | +9.01pp | +1.460pp | 6.92pp |
| 5 | 40 | +8.38pp | +7.61pp | +0.775pp | 9.22pp |
| 8 | 10 | +14.01pp | +11.48pp | +2.520pp | 3.13pp |
| 8 | 20 | +11.35pp | +9.81pp | +1.535pp | 6.27pp |
| 8 | 40 | +8.53pp | +7.71pp | +0.815pp | 8.15pp |
| 12 | 10 | +13.18pp | +10.97pp | +2.205pp | 2.50pp |
| 12 | 20 | +10.45pp | +9.16pp | +1.290pp | 7.66pp |
| 12 | 40 | +7.96pp | +7.14pp | +0.820pp | 6.71pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.498pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 88a32646, the baseline c706a3f3

