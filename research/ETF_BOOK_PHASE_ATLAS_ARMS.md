# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-10）

同日基线网格：格间 spread 4.79pp，格内 band 中位 6.72pp。

**面板一致性：ONE_WORLD** — all 11 faces priced 419f29d59a95d613

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +12.02pp | +8.08pp | -3.935pp | 4.07pp | 跌 |
| 3 | 20 | +9.56pp | +7.34pp | -2.220pp | 7.21pp | 跌 |
| 3 | 40 | +7.12pp | +5.96pp | -1.150pp | 11.04pp | 跌 |
| 5 | 10 | +12.41pp | +8.63pp | -3.775pp | 3.19pp | 跌 |
| 5 | 20 | +9.80pp | +7.65pp | -2.155pp | 6.76pp | 跌 |
| 5 | 40 | +8.09pp | +7.01pp | -1.070pp | 9.33pp | 跌 |
| 8 | 10 | +12.74pp | +9.10pp | -3.645pp | 2.98pp | 跌 |
| 8 | 20 | +10.62pp | +8.53pp | -2.100pp | 6.35pp | 跌 |
| 8 | 40 | +8.18pp | +7.10pp | -1.080pp | 8.32pp | 跌 |
| 12 | 10 | +12.06pp | +8.78pp | -3.285pp | 2.45pp | 跌 |
| 12 | 20 | +9.88pp | +7.98pp | -1.895pp | 7.47pp | 跌 |
| 12 | 40 | +7.58pp | +6.54pp | -1.035pp | 6.76pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -27.34pp, median -2.127pp on the extra 15bp/side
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

## cost05 — **NOT-SEPARABLE**

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.02pp | +10.69pp | +1.330pp | 4.07pp |
| 3 | 20 | +9.56pp | +8.82pp | +0.740pp | 7.21pp |
| 3 | 40 | +7.12pp | +6.73pp | +0.385pp | 11.04pp |
| 5 | 10 | +12.41pp | +11.13pp | +1.275pp | 3.19pp |
| 5 | 20 | +9.80pp | +9.08pp | +0.725pp | 6.76pp |
| 5 | 40 | +8.09pp | +7.73pp | +0.355pp | 9.33pp |
| 8 | 10 | +12.74pp | +11.52pp | +1.230pp | 2.98pp |
| 8 | 20 | +10.62pp | +9.92pp | +0.705pp | 6.35pp |
| 8 | 40 | +8.18pp | +7.82pp | +0.360pp | 8.32pp |
| 12 | 10 | +12.06pp | +10.96pp | +1.105pp | 2.45pp |
| 12 | 20 | +9.88pp | +9.24pp | +0.635pp | 7.47pp |
| 12 | 40 | +7.58pp | +7.22pp | +0.350pp | 6.76pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.715pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost20 — **REJECT**

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.08pp | +10.69pp | -2.605pp | 3.82pp |
| 3 | 20 | +7.34pp | +8.82pp | -1.480pp | 7.12pp |
| 3 | 40 | +5.96pp | +6.73pp | -0.765pp | 11.04pp |
| 5 | 10 | +8.63pp | +11.13pp | -2.500pp | 3.00pp |
| 5 | 20 | +7.65pp | +9.08pp | -1.430pp | 6.61pp |
| 5 | 40 | +7.01pp | +7.73pp | -0.715pp | 9.22pp |
| 8 | 10 | +9.10pp | +11.52pp | -2.415pp | 2.84pp |
| 8 | 20 | +8.53pp | +9.92pp | -1.395pp | 6.31pp |
| 8 | 40 | +7.10pp | +7.82pp | -0.720pp | 8.18pp |
| 12 | 10 | +8.78pp | +10.96pp | -2.180pp | 2.38pp |
| 12 | 20 | +7.98pp | +9.24pp | -1.260pp | 7.38pp |
| 12 | 40 | +6.54pp | +7.22pp | -0.685pp | 6.71pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.413pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost40 — **REJECT**

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +3.02pp | +10.69pp | -7.660pp | 3.53pp |
| 3 | 20 | +4.45pp | +8.82pp | -4.375pp | 6.99pp |
| 3 | 40 | +4.42pp | +6.73pp | -2.310pp | 11.04pp |
| 5 | 10 | +3.79pp | +11.13pp | -7.340pp | 2.79pp |
| 5 | 20 | +4.83pp | +9.08pp | -4.250pp | 6.39pp |
| 5 | 40 | +5.60pp | +7.73pp | -2.130pp | 9.09pp |
| 8 | 10 | +4.42pp | +11.52pp | -7.090pp | 2.66pp |
| 8 | 20 | +5.79pp | +9.92pp | -4.130pp | 6.23pp |
| 8 | 40 | +5.67pp | +7.82pp | -2.150pp | 7.99pp |
| 12 | 10 | +4.48pp | +10.96pp | -6.480pp | 2.31pp |
| 12 | 20 | +5.50pp | +9.24pp | -3.745pp | 7.24pp |
| 12 | 40 | +5.17pp | +7.22pp | -2.055pp | 6.63pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.190pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)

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

## buffer_k05_cost20 — **REJECT**

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.13pp | +10.69pp | -2.550pp | 4.77pp |
| 3 | 20 | +7.33pp | +8.82pp | -1.485pp | 7.20pp |
| 3 | 40 | +6.16pp | +6.73pp | -0.575pp | 11.54pp |
| 5 | 10 | +9.01pp | +11.13pp | -2.130pp | 3.01pp |
| 5 | 20 | +7.64pp | +9.08pp | -1.440pp | 6.27pp |
| 5 | 40 | +7.20pp | +7.73pp | -0.530pp | 9.39pp |
| 8 | 10 | +9.27pp | +11.52pp | -2.250pp | 2.89pp |
| 8 | 20 | +8.35pp | +9.92pp | -1.570pp | 5.75pp |
| 8 | 40 | +6.90pp | +7.82pp | -0.920pp | 7.97pp |
| 12 | 10 | +9.02pp | +10.96pp | -1.940pp | 1.95pp |
| 12 | 20 | +8.05pp | +9.24pp | -1.190pp | 6.83pp |
| 12 | 40 | +6.77pp | +7.22pp | -0.455pp | 6.71pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.462pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost0 — **NOT-SEPARABLE**

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.35pp | +10.69pp | +2.665pp | 4.15pp |
| 3 | 20 | +10.31pp | +8.82pp | +1.490pp | 7.25pp |
| 3 | 40 | +7.50pp | +6.73pp | +0.770pp | 11.04pp |
| 5 | 10 | +13.68pp | +11.13pp | +2.545pp | 3.26pp |
| 5 | 20 | +10.54pp | +9.08pp | +1.455pp | 6.82pp |
| 5 | 40 | +8.44pp | +7.73pp | +0.710pp | 9.37pp |
| 8 | 10 | +13.98pp | +11.52pp | +2.465pp | 3.04pp |
| 8 | 20 | +11.32pp | +9.92pp | +1.405pp | 6.38pp |
| 8 | 40 | +8.54pp | +7.82pp | +0.725pp | 8.37pp |
| 12 | 10 | +13.19pp | +10.96pp | +2.225pp | 2.47pp |
| 12 | 20 | +10.52pp | +9.24pp | +1.280pp | 7.51pp |
| 12 | 40 | +7.92pp | +7.22pp | +0.700pp | 6.77pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.430pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

