# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-02）

同日基线网格：格间 spread 4.82pp，格内 band 中位 6.79pp。

**面板一致性：ONE_WORLD** — all 11 faces priced 0da5db6fb52db845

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

## buffer_k05 — **NOT-SEPARABLE**

buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.13pp | +10.54pp | +0.600pp | 6.05pp |
| 3 | 20 | +10.21pp | +8.80pp | +1.415pp | 9.32pp |
| 3 | 40 | +7.16pp | +6.73pp | +0.430pp | 10.43pp |
| 5 | 10 | +11.40pp | +11.07pp | +0.330pp | 4.91pp |
| 5 | 20 | +9.32pp | +9.04pp | +0.285pp | 5.47pp |
| 5 | 40 | +8.02pp | +7.67pp | +0.345pp | 9.71pp |
| 8 | 10 | +12.06pp | +11.54pp | +0.520pp | 2.11pp |
| 8 | 20 | +10.13pp | +9.93pp | +0.200pp | 5.91pp |
| 8 | 40 | +7.79pp | +7.82pp | -0.035pp | 7.98pp |
| 12 | 10 | +11.14pp | +10.97pp | +0.165pp | 4.92pp |
| 12 | 20 | +10.12pp | +9.16pp | +0.960pp | 6.00pp |
| 12 | 40 | +8.21pp | +7.25pp | +0.950pp | 6.71pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.387pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost05 — **NOT-SEPARABLE**

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.86pp | +10.54pp | +1.325pp | 4.17pp |
| 3 | 20 | +10.30pp | +8.80pp | +1.500pp | 7.42pp |
| 3 | 40 | +7.24pp | +6.73pp | +0.505pp | 10.23pp |
| 5 | 10 | +12.29pp | +11.07pp | +1.220pp | 3.59pp |
| 5 | 20 | +10.14pp | +9.04pp | +1.105pp | 6.91pp |
| 5 | 40 | +8.89pp | +7.67pp | +1.220pp | 9.30pp |
| 8 | 10 | +13.38pp | +11.54pp | +1.830pp | 4.60pp |
| 8 | 20 | +11.09pp | +9.93pp | +1.160pp | 6.24pp |
| 8 | 40 | +8.18pp | +7.82pp | +0.360pp | 7.60pp |
| 12 | 10 | +12.57pp | +10.97pp | +1.595pp | 2.44pp |
| 12 | 20 | +10.39pp | +9.16pp | +1.230pp | 7.60pp |
| 12 | 40 | +7.60pp | +7.25pp | +0.345pp | 6.76pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.220pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost20 — **REJECT**

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.12pp | +10.54pp | -0.415pp | 6.75pp |
| 3 | 20 | +9.51pp | +8.80pp | +0.710pp | 9.42pp |
| 3 | 40 | +6.96pp | +6.73pp | +0.225pp | 9.59pp |
| 5 | 10 | +10.51pp | +11.07pp | -0.570pp | 7.10pp |
| 5 | 20 | +9.62pp | +9.04pp | +0.575pp | 7.25pp |
| 5 | 40 | +7.84pp | +7.67pp | +0.170pp | 9.02pp |
| 8 | 10 | +10.53pp | +11.54pp | -1.020pp | 4.08pp |
| 8 | 20 | +9.73pp | +9.93pp | -0.195pp | 5.83pp |
| 8 | 40 | +7.91pp | +7.82pp | +0.085pp | 6.88pp |
| 12 | 10 | +9.39pp | +10.97pp | -1.585pp | 3.82pp |
| 12 | 20 | +8.79pp | +9.16pp | -0.375pp | 5.97pp |
| 12 | 40 | +7.28pp | +7.25pp | +0.020pp | 7.01pp |

- cells 12/12 judged
- not-worse share 0.500 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.088pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost40 — **REJECT**

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +2.88pp | +10.54pp | -7.655pp | 3.62pp |
| 3 | 20 | +4.45pp | +8.80pp | -4.355pp | 7.02pp |
| 3 | 40 | +4.44pp | +6.73pp | -2.290pp | 10.94pp |
| 5 | 10 | +3.77pp | +11.07pp | -7.300pp | 2.69pp |
| 5 | 20 | +4.80pp | +9.04pp | -4.235pp | 6.61pp |
| 5 | 40 | +5.53pp | +7.67pp | -2.140pp | 8.97pp |
| 8 | 10 | +4.46pp | +11.54pp | -7.090pp | 2.72pp |
| 8 | 20 | +5.82pp | +9.93pp | -4.115pp | 6.13pp |
| 8 | 40 | +5.70pp | +7.82pp | -2.125pp | 7.86pp |
| 12 | 10 | +4.51pp | +10.97pp | -6.460pp | 2.28pp |
| 12 | 20 | +5.41pp | +9.16pp | -3.760pp | 7.37pp |
| 12 | 40 | +5.22pp | +7.25pp | -2.030pp | 6.56pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.175pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)

## buffer_k10 — **NOT-SEPARABLE**

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.72pp | +10.54pp | +0.185pp | 4.16pp |
| 3 | 20 | +8.73pp | +8.80pp | -0.070pp | 7.83pp |
| 3 | 40 | +6.60pp | +6.73pp | -0.130pp | 11.65pp |
| 5 | 10 | +11.98pp | +11.07pp | +0.910pp | 3.54pp |
| 5 | 20 | +9.12pp | +9.04pp | +0.075pp | 6.37pp |
| 5 | 40 | +7.71pp | +7.67pp | +0.040pp | 9.58pp |
| 8 | 10 | +12.09pp | +11.54pp | +0.545pp | 2.55pp |
| 8 | 20 | +10.03pp | +9.93pp | +0.100pp | 5.97pp |
| 8 | 40 | +7.72pp | +7.82pp | -0.100pp | 8.13pp |
| 12 | 10 | +10.95pp | +10.97pp | -0.030pp | 2.68pp |
| 12 | 20 | +9.47pp | +9.16pp | +0.310pp | 6.74pp |
| 12 | 40 | +7.59pp | +7.25pp | +0.340pp | 6.82pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.087pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k20 — **NOT-SEPARABLE**

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.71pp | +10.54pp | +2.170pp | 5.62pp |
| 3 | 20 | +10.55pp | +8.80pp | +1.750pp | 6.22pp |
| 3 | 40 | +6.80pp | +6.73pp | +0.070pp | 11.86pp |
| 5 | 10 | +12.27pp | +11.07pp | +1.190pp | 4.17pp |
| 5 | 20 | +9.53pp | +9.04pp | +0.490pp | 6.53pp |
| 5 | 40 | +8.04pp | +7.67pp | +0.375pp | 10.70pp |
| 8 | 10 | +11.64pp | +11.54pp | +0.095pp | 2.46pp |
| 8 | 20 | +9.54pp | +9.93pp | -0.390pp | 6.54pp |
| 8 | 40 | +8.04pp | +7.82pp | +0.220pp | 8.26pp |
| 12 | 10 | +10.84pp | +10.97pp | -0.135pp | 2.88pp |
| 12 | 20 | +9.48pp | +9.16pp | +0.315pp | 5.65pp |
| 12 | 40 | +7.61pp | +7.25pp | +0.350pp | 7.05pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.333pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k02 — **NOT-SEPARABLE**

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.44pp | +10.54pp | -0.100pp | 4.65pp |
| 3 | 20 | +8.63pp | +8.80pp | -0.165pp | 7.35pp |
| 3 | 40 | +6.87pp | +6.73pp | +0.135pp | 10.92pp |
| 5 | 10 | +11.16pp | +11.07pp | +0.085pp | 3.28pp |
| 5 | 20 | +9.01pp | +9.04pp | -0.035pp | 5.40pp |
| 5 | 40 | +8.08pp | +7.67pp | +0.410pp | 9.51pp |
| 8 | 10 | +12.18pp | +11.54pp | +0.635pp | 2.48pp |
| 8 | 20 | +9.96pp | +9.93pp | +0.025pp | 5.64pp |
| 8 | 40 | +7.81pp | +7.82pp | -0.010pp | 7.84pp |
| 12 | 10 | +11.13pp | +10.97pp | +0.155pp | 2.85pp |
| 12 | 20 | +9.18pp | +9.16pp | +0.015pp | 7.37pp |
| 12 | 40 | +7.76pp | +7.25pp | +0.505pp | 6.79pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.055pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k40 — **NOT-SEPARABLE**

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.02pp | +10.54pp | +1.480pp | 5.97pp |
| 3 | 20 | +9.70pp | +8.80pp | +0.900pp | 6.09pp |
| 3 | 40 | +6.89pp | +6.73pp | +0.165pp | 11.56pp |
| 5 | 10 | +12.65pp | +11.07pp | +1.575pp | 5.10pp |
| 5 | 20 | +9.92pp | +9.04pp | +0.880pp | 6.31pp |
| 5 | 40 | +8.55pp | +7.67pp | +0.885pp | 9.64pp |
| 8 | 10 | +11.32pp | +11.54pp | -0.220pp | 2.54pp |
| 8 | 20 | +9.76pp | +9.93pp | -0.175pp | 4.65pp |
| 8 | 40 | +7.98pp | +7.82pp | +0.160pp | 7.94pp |
| 12 | 10 | +11.75pp | +10.97pp | +0.775pp | 3.15pp |
| 12 | 20 | +9.92pp | +9.16pp | +0.755pp | 5.51pp |
| 12 | 40 | +8.36pp | +7.25pp | +1.100pp | 7.98pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.828pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k05_cost20 — **REJECT**

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.11pp | +10.54pp | -2.430pp | 4.94pp |
| 3 | 20 | +7.29pp | +8.80pp | -1.515pp | 7.16pp |
| 3 | 40 | +6.11pp | +6.73pp | -0.625pp | 11.45pp |
| 5 | 10 | +8.98pp | +11.07pp | -2.095pp | 3.03pp |
| 5 | 20 | +7.59pp | +9.04pp | -1.450pp | 6.43pp |
| 5 | 40 | +7.16pp | +7.67pp | -0.510pp | 9.37pp |
| 8 | 10 | +9.29pp | +11.54pp | -2.250pp | 2.97pp |
| 8 | 20 | +8.35pp | +9.93pp | -1.580pp | 5.73pp |
| 8 | 40 | +6.95pp | +7.82pp | -0.870pp | 7.90pp |
| 12 | 10 | +9.03pp | +10.97pp | -1.945pp | 1.94pp |
| 12 | 20 | +8.04pp | +9.16pp | -1.125pp | 6.94pp |
| 12 | 40 | +6.84pp | +7.25pp | -0.415pp | 6.63pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.482pp (floor -0.05pp)
- resolvable share 0.083 (|delta| > the cell's own band; floor 0.50)

## cost0 — **NOT-SEPARABLE**

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.22pp | +10.54pp | +2.685pp | 4.25pp |
| 3 | 20 | +10.29pp | +8.80pp | +1.490pp | 7.47pp |
| 3 | 40 | +7.48pp | +6.73pp | +0.750pp | 10.95pp |
| 5 | 10 | +13.64pp | +11.07pp | +2.570pp | 3.25pp |
| 5 | 20 | +10.49pp | +9.04pp | +1.450pp | 6.95pp |
| 5 | 40 | +8.39pp | +7.67pp | +0.720pp | 9.24pp |
| 8 | 10 | +14.01pp | +11.54pp | +2.465pp | 3.10pp |
| 8 | 20 | +11.33pp | +9.93pp | +1.400pp | 6.26pp |
| 8 | 40 | +8.54pp | +7.82pp | +0.720pp | 8.23pp |
| 12 | 10 | +13.21pp | +10.97pp | +2.230pp | 2.47pp |
| 12 | 20 | +10.45pp | +9.16pp | +1.285pp | 7.64pp |
| 12 | 40 | +7.94pp | +7.25pp | +0.685pp | 6.77pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.425pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

