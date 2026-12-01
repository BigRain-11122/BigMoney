# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-11-30）

同日基线网格：格间 spread 4.86pp，格内 band 中位 6.76pp。

**面板一致性：MIXED_WORLDS** — 11 faces priced 3 different panels (612e4257, 706c06e0, 9845cbf8): per-cell deltas across worlds are world differences, not rule effects

（判词不发布：本表的每个 Δ 都是「同一格、臂减基线」，跨面板相减得到的是世界差，不是规则效应。标签原文保留在 `verdict_if_coherent`；把臂重建到同一面板后自动恢复。）

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +11.59pp | +10.47pp | -1.120pp | 4.54pp | 跌 |
| 3 | 20 | +9.02pp | +8.93pp | -0.090pp | 7.29pp | 跌 |
| 3 | 40 | +6.75pp | +6.25pp | -0.500pp | 11.97pp | 跌 |
| 5 | 10 | +12.32pp | +9.50pp | -2.820pp | 3.42pp | 跌 |
| 5 | 20 | +9.59pp | +9.40pp | -0.185pp | 6.41pp | 跌 |
| 5 | 40 | +7.84pp | +7.39pp | -0.450pp | 10.18pp | 跌 |
| 8 | 10 | +12.78pp | +9.97pp | -2.810pp | 3.21pp | 跌 |
| 8 | 20 | +10.50pp | +8.76pp | -1.745pp | 6.26pp | 跌 |
| 8 | 40 | +8.24pp | +7.08pp | -1.155pp | 8.86pp | 跌 |
| 12 | 10 | +12.23pp | +8.88pp | -3.360pp | 2.82pp | 跌 |
| 12 | 20 | +9.70pp | +8.23pp | -1.460pp | 7.14pp | 跌 |
| 12 | 40 | +7.59pp | +7.04pp | -0.550pp | 7.02pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -16.25pp, median -1.138pp on the extra 15bp/side
- rising cells 0/12 (2 allowed), 0 of them beyond their own band
- the cells that do not fall stay inside their own band, and the family drains: no cell's wobble reads as a gain

## buffer_k05 — **NOT-SEPARABLE**

buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.56pp | +10.50pp | +0.060pp | 5.12pp |
| 3 | 20 | +8.63pp | +8.77pp | -0.135pp | 7.18pp |
| 3 | 40 | +6.82pp | +6.66pp | +0.165pp | 11.48pp |
| 5 | 10 | +11.35pp | +11.02pp | +0.325pp | 3.15pp |
| 5 | 20 | +8.90pp | +8.97pp | -0.065pp | 6.44pp |
| 5 | 40 | +7.82pp | +7.62pp | +0.200pp | 9.42pp |
| 8 | 10 | +11.57pp | +11.51pp | +0.060pp | 3.10pp |
| 8 | 20 | +9.64pp | +9.87pp | -0.225pp | 5.72pp |
| 8 | 40 | +7.62pp | +7.76pp | -0.135pp | 7.93pp |
| 12 | 10 | +11.11pp | +10.96pp | +0.145pp | 1.97pp |
| 12 | 20 | +9.18pp | +9.08pp | +0.100pp | 6.90pp |
| 12 | 40 | +7.45pp | +7.19pp | +0.255pp | 6.70pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.080pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.59pp | +10.50pp | +1.090pp | 4.54pp |
| 3 | 20 | +9.02pp | +8.77pp | +0.250pp | 7.29pp |
| 3 | 40 | +6.75pp | +6.66pp | +0.095pp | 11.97pp |
| 5 | 10 | +12.32pp | +11.02pp | +1.300pp | 3.42pp |
| 5 | 20 | +9.59pp | +8.97pp | +0.615pp | 6.41pp |
| 5 | 40 | +7.84pp | +7.62pp | +0.230pp | 10.18pp |
| 8 | 10 | +12.78pp | +11.51pp | +1.270pp | 3.21pp |
| 8 | 20 | +10.50pp | +9.87pp | +0.630pp | 6.26pp |
| 8 | 40 | +8.24pp | +7.76pp | +0.480pp | 8.86pp |
| 12 | 10 | +12.23pp | +10.96pp | +1.270pp | 2.82pp |
| 12 | 20 | +9.70pp | +9.08pp | +0.615pp | 7.14pp |
| 12 | 40 | +7.59pp | +7.19pp | +0.400pp | 7.02pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.615pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

## cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.47pp | +10.50pp | -0.030pp | 6.81pp |
| 3 | 20 | +8.93pp | +8.77pp | +0.160pp | 8.34pp |
| 3 | 40 | +6.25pp | +6.66pp | -0.405pp | 11.63pp |
| 5 | 10 | +9.50pp | +11.02pp | -1.520pp | 5.34pp |
| 5 | 20 | +9.40pp | +8.97pp | +0.430pp | 7.28pp |
| 5 | 40 | +7.39pp | +7.62pp | -0.220pp | 9.56pp |
| 8 | 10 | +9.97pp | +11.51pp | -1.540pp | 3.65pp |
| 8 | 20 | +8.76pp | +9.87pp | -1.115pp | 6.41pp |
| 8 | 40 | +7.08pp | +7.76pp | -0.675pp | 8.71pp |
| 12 | 10 | +8.88pp | +10.96pp | -2.090pp | 2.73pp |
| 12 | 20 | +8.23pp | +9.08pp | -0.845pp | 7.02pp |
| 12 | 40 | +7.04pp | +7.19pp | -0.150pp | 7.42pp |

- cells 12/12 judged
- not-worse share 0.333 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.540pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

## cost40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +2.50pp | +10.50pp | -8.005pp | 5.95pp |
| 3 | 20 | +5.58pp | +8.77pp | -3.190pp | 6.59pp |
| 3 | 40 | +5.17pp | +6.66pp | -1.490pp | 12.13pp |
| 5 | 10 | +3.72pp | +11.02pp | -7.300pp | 3.77pp |
| 5 | 20 | +5.99pp | +8.97pp | -2.985pp | 6.08pp |
| 5 | 40 | +5.83pp | +7.62pp | -1.780pp | 9.36pp |
| 8 | 10 | +4.92pp | +11.51pp | -6.585pp | 3.19pp |
| 8 | 20 | +5.26pp | +9.87pp | -4.610pp | 6.08pp |
| 8 | 40 | +5.84pp | +7.76pp | -1.920pp | 8.21pp |
| 12 | 10 | +4.61pp | +10.96pp | -6.355pp | 2.69pp |
| 12 | 20 | +5.45pp | +9.08pp | -3.630pp | 7.03pp |
| 12 | 40 | +5.68pp | +7.19pp | -1.510pp | 6.76pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -3.410pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 706c06e0, the baseline 9845cbf8

## buffer_k10 — **NOT-SEPARABLE**

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.66pp | +10.50pp | +0.160pp | 4.17pp |
| 3 | 20 | +8.70pp | +8.77pp | -0.070pp | 7.78pp |
| 3 | 40 | +6.52pp | +6.66pp | -0.135pp | 11.62pp |
| 5 | 10 | +11.95pp | +11.02pp | +0.930pp | 3.59pp |
| 5 | 20 | +9.16pp | +8.97pp | +0.190pp | 6.39pp |
| 5 | 40 | +8.27pp | +7.62pp | +0.655pp | 9.60pp |
| 8 | 10 | +12.11pp | +11.51pp | +0.595pp | 4.06pp |
| 8 | 20 | +9.90pp | +9.87pp | +0.035pp | 5.48pp |
| 8 | 40 | +8.03pp | +7.76pp | +0.270pp | 7.92pp |
| 12 | 10 | +10.92pp | +10.96pp | -0.045pp | 5.11pp |
| 12 | 20 | +9.38pp | +9.08pp | +0.300pp | 6.64pp |
| 12 | 40 | +8.15pp | +7.19pp | +0.965pp | 6.99pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.230pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.60pp | +10.50pp | +1.095pp | 4.78pp |
| 3 | 20 | +8.83pp | +8.77pp | +0.065pp | 7.09pp |
| 3 | 40 | +6.17pp | +6.66pp | -0.485pp | 12.35pp |
| 5 | 10 | +11.53pp | +11.02pp | +0.510pp | 4.00pp |
| 5 | 20 | +9.29pp | +8.97pp | +0.325pp | 6.08pp |
| 5 | 40 | +7.47pp | +7.62pp | -0.145pp | 10.98pp |
| 8 | 10 | +11.41pp | +11.51pp | -0.100pp | 2.69pp |
| 8 | 20 | +9.76pp | +9.87pp | -0.110pp | 6.28pp |
| 8 | 40 | +8.17pp | +7.76pp | +0.410pp | 8.43pp |
| 12 | 10 | +10.94pp | +10.96pp | -0.025pp | 2.89pp |
| 12 | 20 | +9.21pp | +9.08pp | +0.135pp | 5.62pp |
| 12 | 40 | +7.59pp | +7.19pp | +0.400pp | 7.61pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.100pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

## buffer_k02 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.23pp | +10.50pp | -0.270pp | 4.73pp |
| 3 | 20 | +8.06pp | +8.77pp | -0.705pp | 7.29pp |
| 3 | 40 | +6.46pp | +6.66pp | -0.200pp | 11.95pp |
| 5 | 10 | +11.21pp | +11.02pp | +0.195pp | 3.27pp |
| 5 | 20 | +8.84pp | +8.97pp | -0.135pp | 6.25pp |
| 5 | 40 | +7.50pp | +7.62pp | -0.120pp | 10.12pp |
| 8 | 10 | +11.53pp | +11.51pp | +0.015pp | 3.28pp |
| 8 | 20 | +9.78pp | +9.87pp | -0.095pp | 5.84pp |
| 8 | 40 | +7.87pp | +7.76pp | +0.105pp | 8.52pp |
| 12 | 10 | +11.05pp | +10.96pp | +0.085pp | 2.32pp |
| 12 | 20 | +9.05pp | +9.08pp | -0.025pp | 7.14pp |
| 12 | 40 | +7.35pp | +7.19pp | +0.160pp | 7.23pp |

- cells 12/12 judged
- not-worse share 0.750 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.060pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

## buffer_k40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.78pp | +10.50pp | +2.280pp | 5.58pp |
| 3 | 20 | +8.55pp | +8.77pp | -0.210pp | 7.03pp |
| 3 | 40 | +5.88pp | +6.66pp | -0.770pp | 12.71pp |
| 5 | 10 | +12.38pp | +11.02pp | +1.355pp | 4.54pp |
| 5 | 20 | +9.78pp | +8.97pp | +0.805pp | 5.80pp |
| 5 | 40 | +7.55pp | +7.62pp | -0.060pp | 11.69pp |
| 8 | 10 | +11.60pp | +11.51pp | +0.090pp | 4.45pp |
| 8 | 20 | +9.41pp | +9.87pp | -0.455pp | 6.31pp |
| 8 | 40 | +8.18pp | +7.76pp | +0.415pp | 9.68pp |
| 12 | 10 | +11.39pp | +10.96pp | +0.425pp | 2.73pp |
| 12 | 20 | +9.72pp | +9.08pp | +0.640pp | 5.90pp |
| 12 | 40 | +8.65pp | +7.19pp | +1.465pp | 8.30pp |

- cells 12/12 judged
- not-worse share 0.750 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.420pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

## buffer_k05_cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +7.81pp | +10.50pp | -2.690pp | 5.20pp |
| 3 | 20 | +6.74pp | +8.77pp | -2.025pp | 7.29pp |
| 3 | 40 | +5.41pp | +6.66pp | -1.245pp | 12.24pp |
| 5 | 10 | +9.10pp | +11.02pp | -1.920pp | 2.91pp |
| 5 | 20 | +7.17pp | +8.97pp | -1.805pp | 6.13pp |
| 5 | 40 | +6.94pp | +7.62pp | -0.675pp | 10.46pp |
| 8 | 10 | +9.30pp | +11.51pp | -2.210pp | 3.47pp |
| 8 | 20 | +8.21pp | +9.87pp | -1.660pp | 5.82pp |
| 8 | 40 | +7.13pp | +7.76pp | -0.625pp | 8.45pp |
| 12 | 10 | +8.83pp | +10.96pp | -2.135pp | 2.25pp |
| 12 | 20 | +7.83pp | +9.08pp | -1.255pp | 6.48pp |
| 12 | 40 | +6.88pp | +7.19pp | -0.310pp | 6.95pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.732pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

## cost0 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.98pp | +10.50pp | +2.480pp | 4.66pp |
| 3 | 20 | +9.76pp | +8.77pp | +0.990pp | 7.31pp |
| 3 | 40 | +6.78pp | +6.66pp | +0.125pp | 11.61pp |
| 5 | 10 | +14.16pp | +11.02pp | +3.140pp | 3.49pp |
| 5 | 20 | +10.61pp | +8.97pp | +1.640pp | 6.46pp |
| 5 | 40 | +7.53pp | +7.62pp | -0.085pp | 10.23pp |
| 8 | 10 | +13.61pp | +11.51pp | +2.095pp | 4.25pp |
| 8 | 20 | +10.54pp | +9.87pp | +0.665pp | 6.28pp |
| 8 | 40 | +8.60pp | +7.76pp | +0.840pp | 8.48pp |
| 12 | 10 | +13.59pp | +10.96pp | +2.620pp | 2.79pp |
| 12 | 20 | +10.33pp | +9.08pp | +1.250pp | 7.18pp |
| 12 | 40 | +7.62pp | +7.19pp | +0.425pp | 7.45pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.120pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 612e4257, the baseline 9845cbf8

