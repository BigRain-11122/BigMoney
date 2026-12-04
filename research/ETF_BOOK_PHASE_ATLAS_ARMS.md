# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-04）

同日基线网格：格间 spread 4.72pp，格内 band 中位 6.49pp。

**面板一致性：MIXED_WORLDS** — 11 faces priced 2 different panels (0da5db6f, 88a32646): per-cell deltas across worlds are world differences, not rule effects

（判词不发布：本表的每个 Δ 都是「同一格、臂减基线」，跨面板相减得到的是世界差，不是规则效应。标签原文保留在 `verdict_if_coherent`；把臂重建到同一面板后自动恢复。）

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +11.86pp | +10.12pp | -1.740pp | 4.17pp | 跌 |
| 3 | 20 | +10.30pp | +9.51pp | -0.790pp | 7.42pp | 跌 |
| 3 | 40 | +7.24pp | +6.96pp | -0.280pp | 10.23pp | 跌 |
| 5 | 10 | +12.29pp | +10.51pp | -1.790pp | 3.59pp | 跌 |
| 5 | 20 | +10.14pp | +9.62pp | -0.530pp | 6.91pp | 跌 |
| 5 | 40 | +8.89pp | +7.84pp | -1.050pp | 9.30pp | 跌 |
| 8 | 10 | +13.38pp | +10.53pp | -2.850pp | 4.60pp | 跌 |
| 8 | 20 | +11.09pp | +9.73pp | -1.355pp | 6.24pp | 跌 |
| 8 | 40 | +8.18pp | +7.91pp | -0.275pp | 7.60pp | 跌 |
| 12 | 10 | +12.57pp | +9.39pp | -3.180pp | 2.44pp | 跌 |
| 12 | 20 | +10.39pp | +8.79pp | -1.605pp | 7.60pp | 跌 |
| 12 | 40 | +7.60pp | +7.28pp | -0.325pp | 6.76pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -15.77pp, median -1.203pp on the extra 15bp/side
- rising cells 0/12 (2 allowed), 0 of them beyond their own band
- the cells that do not fall stay inside their own band, and the family drains: no cell's wobble reads as a gain

## buffer_k05 — **REJECT**

buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.59pp | +10.53pp | +0.065pp | 5.15pp |
| 3 | 20 | +8.66pp | +8.71pp | -0.050pp | 7.22pp |
| 3 | 40 | +6.88pp | +6.83pp | +0.055pp | 11.35pp |
| 5 | 10 | +11.40pp | +11.05pp | +0.345pp | 3.19pp |
| 5 | 20 | +8.95pp | +9.38pp | -0.435pp | 6.47pp |
| 5 | 40 | +7.88pp | +8.10pp | -0.215pp | 9.40pp |
| 8 | 10 | +11.59pp | +11.54pp | +0.045pp | 3.03pp |
| 8 | 20 | +9.68pp | +9.94pp | -0.260pp | 5.79pp |
| 8 | 40 | +7.65pp | +7.80pp | -0.155pp | 7.94pp |
| 12 | 10 | +11.12pp | +10.96pp | +0.160pp | 2.00pp |
| 12 | 20 | +9.27pp | +9.16pp | +0.105pp | 7.00pp |
| 12 | 40 | +7.48pp | +7.26pp | +0.220pp | 6.65pp |

- cells 12/12 judged
- not-worse share 0.667 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.050pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.86pp | +10.53pp | +1.335pp | 4.17pp |
| 3 | 20 | +10.30pp | +8.71pp | +1.590pp | 7.42pp |
| 3 | 40 | +7.24pp | +6.83pp | +0.410pp | 10.23pp |
| 5 | 10 | +12.29pp | +11.05pp | +1.240pp | 3.59pp |
| 5 | 20 | +10.14pp | +9.38pp | +0.760pp | 6.91pp |
| 5 | 40 | +8.89pp | +8.10pp | +0.795pp | 9.30pp |
| 8 | 10 | +13.38pp | +11.54pp | +1.830pp | 4.60pp |
| 8 | 20 | +11.09pp | +9.94pp | +1.150pp | 6.24pp |
| 8 | 40 | +8.18pp | +7.80pp | +0.375pp | 7.60pp |
| 12 | 10 | +12.57pp | +10.96pp | +1.615pp | 2.44pp |
| 12 | 20 | +10.39pp | +9.16pp | +1.230pp | 7.60pp |
| 12 | 40 | +7.60pp | +7.26pp | +0.340pp | 6.76pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.190pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.12pp | +10.53pp | -0.405pp | 6.75pp |
| 3 | 20 | +9.51pp | +8.71pp | +0.800pp | 9.42pp |
| 3 | 40 | +6.96pp | +6.83pp | +0.130pp | 9.59pp |
| 5 | 10 | +10.51pp | +11.05pp | -0.550pp | 7.10pp |
| 5 | 20 | +9.62pp | +9.38pp | +0.230pp | 7.25pp |
| 5 | 40 | +7.84pp | +8.10pp | -0.255pp | 9.02pp |
| 8 | 10 | +10.53pp | +11.54pp | -1.020pp | 4.08pp |
| 8 | 20 | +9.73pp | +9.94pp | -0.205pp | 5.83pp |
| 8 | 40 | +7.91pp | +7.80pp | +0.100pp | 6.88pp |
| 12 | 10 | +9.39pp | +10.96pp | -1.565pp | 3.82pp |
| 12 | 20 | +8.79pp | +9.16pp | -0.375pp | 5.97pp |
| 12 | 40 | +7.28pp | +7.26pp | +0.015pp | 7.01pp |

- cells 12/12 judged
- not-worse share 0.417 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.230pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## cost40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +2.88pp | +10.53pp | -7.645pp | 3.62pp |
| 3 | 20 | +4.45pp | +8.71pp | -4.265pp | 7.02pp |
| 3 | 40 | +4.44pp | +6.83pp | -2.385pp | 10.94pp |
| 5 | 10 | +3.77pp | +11.05pp | -7.280pp | 2.69pp |
| 5 | 20 | +4.80pp | +9.38pp | -4.580pp | 6.61pp |
| 5 | 40 | +5.53pp | +8.10pp | -2.565pp | 8.97pp |
| 8 | 10 | +4.46pp | +11.54pp | -7.090pp | 2.72pp |
| 8 | 20 | +5.82pp | +9.94pp | -4.125pp | 6.13pp |
| 8 | 40 | +5.70pp | +7.80pp | -2.110pp | 7.86pp |
| 12 | 10 | +4.51pp | +10.96pp | -6.440pp | 2.28pp |
| 12 | 20 | +5.41pp | +9.16pp | -3.760pp | 7.37pp |
| 12 | 40 | +5.22pp | +7.26pp | -2.035pp | 6.56pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.195pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## buffer_k10 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.72pp | +10.53pp | +0.195pp | 4.16pp |
| 3 | 20 | +8.73pp | +8.71pp | +0.020pp | 7.83pp |
| 3 | 40 | +6.60pp | +6.83pp | -0.225pp | 11.65pp |
| 5 | 10 | +11.98pp | +11.05pp | +0.930pp | 3.54pp |
| 5 | 20 | +9.12pp | +9.38pp | -0.270pp | 6.37pp |
| 5 | 40 | +7.71pp | +8.10pp | -0.385pp | 9.58pp |
| 8 | 10 | +12.09pp | +11.54pp | +0.545pp | 2.55pp |
| 8 | 20 | +10.03pp | +9.94pp | +0.090pp | 5.97pp |
| 8 | 40 | +7.72pp | +7.80pp | -0.085pp | 8.13pp |
| 12 | 10 | +10.95pp | +10.96pp | -0.010pp | 2.68pp |
| 12 | 20 | +9.47pp | +9.16pp | +0.310pp | 6.74pp |
| 12 | 40 | +7.59pp | +7.26pp | +0.335pp | 6.82pp |

- cells 12/12 judged
- not-worse share 0.750 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.055pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## buffer_k20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.71pp | +10.53pp | +2.180pp | 5.62pp |
| 3 | 20 | +10.55pp | +8.71pp | +1.840pp | 6.22pp |
| 3 | 40 | +6.80pp | +6.83pp | -0.025pp | 11.86pp |
| 5 | 10 | +12.27pp | +11.05pp | +1.210pp | 4.17pp |
| 5 | 20 | +9.53pp | +9.38pp | +0.145pp | 6.53pp |
| 5 | 40 | +8.04pp | +8.10pp | -0.050pp | 10.70pp |
| 8 | 10 | +11.64pp | +11.54pp | +0.095pp | 2.46pp |
| 8 | 20 | +9.54pp | +9.94pp | -0.400pp | 6.54pp |
| 8 | 40 | +8.04pp | +7.80pp | +0.235pp | 8.26pp |
| 12 | 10 | +10.84pp | +10.96pp | -0.115pp | 2.88pp |
| 12 | 20 | +9.48pp | +9.16pp | +0.315pp | 5.65pp |
| 12 | 40 | +7.61pp | +7.26pp | +0.345pp | 7.05pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.190pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## buffer_k02 — **NOT-SEPARABLE**

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.28pp | +10.53pp | +2.750pp | 5.75pp |
| 3 | 20 | +10.07pp | +8.71pp | +1.360pp | 8.76pp |
| 3 | 40 | +7.04pp | +6.83pp | +0.220pp | 9.68pp |
| 5 | 10 | +12.18pp | +11.05pp | +1.120pp | 6.66pp |
| 5 | 20 | +10.53pp | +9.38pp | +1.145pp | 5.77pp |
| 5 | 40 | +7.88pp | +8.10pp | -0.215pp | 9.46pp |
| 8 | 10 | +11.51pp | +11.54pp | -0.040pp | 2.97pp |
| 8 | 20 | +10.30pp | +9.94pp | +0.365pp | 5.88pp |
| 8 | 40 | +8.13pp | +7.80pp | +0.330pp | 7.80pp |
| 12 | 10 | +11.60pp | +10.96pp | +0.640pp | 1.74pp |
| 12 | 20 | +9.24pp | +9.16pp | +0.080pp | 7.40pp |
| 12 | 40 | +7.82pp | +7.26pp | +0.555pp | 6.78pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.460pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.02pp | +10.53pp | +1.490pp | 5.97pp |
| 3 | 20 | +9.70pp | +8.71pp | +0.990pp | 6.09pp |
| 3 | 40 | +6.89pp | +6.83pp | +0.070pp | 11.56pp |
| 5 | 10 | +12.65pp | +11.05pp | +1.595pp | 5.10pp |
| 5 | 20 | +9.92pp | +9.38pp | +0.535pp | 6.31pp |
| 5 | 40 | +8.55pp | +8.10pp | +0.460pp | 9.64pp |
| 8 | 10 | +11.32pp | +11.54pp | -0.220pp | 2.54pp |
| 8 | 20 | +9.76pp | +9.94pp | -0.185pp | 4.65pp |
| 8 | 40 | +7.98pp | +7.80pp | +0.175pp | 7.94pp |
| 12 | 10 | +11.75pp | +10.96pp | +0.795pp | 3.15pp |
| 12 | 20 | +9.92pp | +9.16pp | +0.755pp | 5.51pp |
| 12 | 40 | +8.36pp | +7.26pp | +1.095pp | 7.98pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.645pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## buffer_k05_cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.11pp | +10.53pp | -2.420pp | 4.94pp |
| 3 | 20 | +7.29pp | +8.71pp | -1.425pp | 7.16pp |
| 3 | 40 | +6.11pp | +6.83pp | -0.720pp | 11.45pp |
| 5 | 10 | +8.98pp | +11.05pp | -2.075pp | 3.03pp |
| 5 | 20 | +7.59pp | +9.38pp | -1.795pp | 6.43pp |
| 5 | 40 | +7.16pp | +8.10pp | -0.935pp | 9.37pp |
| 8 | 10 | +9.29pp | +11.54pp | -2.250pp | 2.97pp |
| 8 | 20 | +8.35pp | +9.94pp | -1.590pp | 5.73pp |
| 8 | 40 | +6.95pp | +7.80pp | -0.855pp | 7.90pp |
| 12 | 10 | +9.03pp | +10.96pp | -1.925pp | 1.94pp |
| 12 | 20 | +8.04pp | +9.16pp | -1.125pp | 6.94pp |
| 12 | 40 | +6.84pp | +7.26pp | -0.420pp | 6.63pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.508pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

## cost0 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.22pp | +10.53pp | +2.695pp | 4.25pp |
| 3 | 20 | +10.29pp | +8.71pp | +1.580pp | 7.47pp |
| 3 | 40 | +7.48pp | +6.83pp | +0.655pp | 10.95pp |
| 5 | 10 | +13.64pp | +11.05pp | +2.590pp | 3.25pp |
| 5 | 20 | +10.49pp | +9.38pp | +1.105pp | 6.95pp |
| 5 | 40 | +8.39pp | +8.10pp | +0.295pp | 9.24pp |
| 8 | 10 | +14.01pp | +11.54pp | +2.465pp | 3.10pp |
| 8 | 20 | +11.33pp | +9.94pp | +1.390pp | 6.26pp |
| 8 | 40 | +8.54pp | +7.80pp | +0.735pp | 8.23pp |
| 12 | 10 | +13.21pp | +10.96pp | +2.250pp | 2.47pp |
| 12 | 20 | +10.45pp | +9.16pp | +1.285pp | 7.64pp |
| 12 | 40 | +7.94pp | +7.26pp | +0.680pp | 6.77pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.337pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 0da5db6f, the baseline 88a32646

