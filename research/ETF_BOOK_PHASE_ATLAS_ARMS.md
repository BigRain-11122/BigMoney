# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-25）

同日基线网格：格间 spread 4.50pp，格内 band 中位 6.84pp。

**面板一致性：ONE_WORLD** — all 11 faces priced 5b1f09d324cdaa32

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +12.06pp | +8.12pp | -3.945pp | 4.13pp | 跌 |
| 3 | 20 | +9.47pp | +7.25pp | -2.225pp | 7.32pp | 跌 |
| 3 | 40 | +7.16pp | +5.97pp | -1.185pp | 10.86pp | 跌 |
| 5 | 10 | +12.38pp | +8.62pp | -3.755pp | 3.39pp | 跌 |
| 5 | 20 | +9.87pp | +7.71pp | -2.160pp | 6.66pp | 跌 |
| 5 | 40 | +8.09pp | +7.02pp | -1.065pp | 9.55pp | 跌 |
| 8 | 10 | +12.49pp | +8.86pp | -3.640pp | 2.89pp | 跌 |
| 8 | 20 | +10.49pp | +8.39pp | -2.095pp | 6.29pp | 跌 |
| 8 | 40 | +8.11pp | +7.03pp | -1.080pp | 8.45pp | 跌 |
| 12 | 10 | +12.03pp | +8.71pp | -3.320pp | 2.39pp | 跌 |
| 12 | 20 | +9.79pp | +7.88pp | -1.920pp | 7.29pp | 跌 |
| 12 | 40 | +7.54pp | +6.51pp | -1.030pp | 7.08pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -27.42pp, median -2.128pp on the extra 15bp/side
- rising cells 0/12 (2 allowed), 0 of them beyond their own band
- the cells that do not fall stay inside their own band, and the family drains: no cell's wobble reads as a gain

## buffer_k05 — **REJECT**

buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.57pp | +10.72pp | -0.150pp | 4.90pp |
| 3 | 20 | +8.56pp | +8.73pp | -0.170pp | 7.34pp |
| 3 | 40 | +6.93pp | +6.76pp | +0.170pp | 11.38pp |
| 5 | 10 | +11.39pp | +11.12pp | +0.270pp | 3.07pp |
| 5 | 20 | +9.07pp | +9.14pp | -0.070pp | 6.37pp |
| 5 | 40 | +7.87pp | +7.72pp | +0.145pp | 9.54pp |
| 8 | 10 | +11.39pp | +11.27pp | +0.120pp | 2.89pp |
| 8 | 20 | +9.61pp | +9.79pp | -0.185pp | 5.69pp |
| 8 | 40 | +7.49pp | +7.75pp | -0.265pp | 8.27pp |
| 12 | 10 | +11.07pp | +10.91pp | +0.160pp | 1.95pp |
| 12 | 20 | +9.21pp | +9.15pp | +0.060pp | 6.60pp |
| 12 | 40 | +7.46pp | +7.20pp | +0.265pp | 7.09pp |

- cells 12/12 judged
- not-worse share 0.750 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.090pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost05 — **NOT-SEPARABLE**

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.06pp | +10.72pp | +1.335pp | 4.13pp |
| 3 | 20 | +9.47pp | +8.73pp | +0.745pp | 7.32pp |
| 3 | 40 | +7.16pp | +6.76pp | +0.395pp | 10.86pp |
| 5 | 10 | +12.38pp | +11.12pp | +1.255pp | 3.39pp |
| 5 | 20 | +9.87pp | +9.14pp | +0.725pp | 6.66pp |
| 5 | 40 | +8.09pp | +7.72pp | +0.360pp | 9.55pp |
| 8 | 10 | +12.49pp | +11.27pp | +1.225pp | 2.89pp |
| 8 | 20 | +10.49pp | +9.79pp | +0.700pp | 6.29pp |
| 8 | 40 | +8.11pp | +7.75pp | +0.360pp | 8.45pp |
| 12 | 10 | +12.03pp | +10.91pp | +1.110pp | 2.39pp |
| 12 | 20 | +9.79pp | +9.15pp | +0.645pp | 7.29pp |
| 12 | 40 | +7.54pp | +7.20pp | +0.350pp | 7.08pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.712pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost20 — **REJECT**

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.12pp | +10.72pp | -2.610pp | 3.88pp |
| 3 | 20 | +7.25pp | +8.73pp | -1.480pp | 7.27pp |
| 3 | 40 | +5.97pp | +6.76pp | -0.790pp | 10.89pp |
| 5 | 10 | +8.62pp | +11.12pp | -2.500pp | 3.21pp |
| 5 | 20 | +7.71pp | +9.14pp | -1.435pp | 6.52pp |
| 5 | 40 | +7.02pp | +7.72pp | -0.705pp | 9.49pp |
| 8 | 10 | +8.86pp | +11.27pp | -2.415pp | 2.76pp |
| 8 | 20 | +8.39pp | +9.79pp | -1.395pp | 6.19pp |
| 8 | 40 | +7.03pp | +7.75pp | -0.720pp | 8.35pp |
| 12 | 10 | +8.71pp | +10.91pp | -2.210pp | 2.33pp |
| 12 | 20 | +7.88pp | +9.15pp | -1.275pp | 7.12pp |
| 12 | 40 | +6.51pp | +7.20pp | -0.680pp | 7.05pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.415pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost40 — **REJECT**

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +3.06pp | +10.72pp | -7.665pp | 3.57pp |
| 3 | 20 | +4.34pp | +8.73pp | -4.385pp | 7.04pp |
| 3 | 40 | +4.42pp | +6.76pp | -2.345pp | 10.95pp |
| 5 | 10 | +3.79pp | +11.12pp | -7.335pp | 2.98pp |
| 5 | 20 | +4.88pp | +9.14pp | -4.255pp | 6.36pp |
| 5 | 40 | +5.62pp | +7.72pp | -2.110pp | 9.40pp |
| 8 | 10 | +4.20pp | +11.27pp | -7.070pp | 2.61pp |
| 8 | 20 | +5.66pp | +9.79pp | -4.135pp | 6.08pp |
| 8 | 40 | +5.61pp | +7.75pp | -2.145pp | 8.21pp |
| 12 | 10 | +4.37pp | +10.91pp | -6.545pp | 2.25pp |
| 12 | 20 | +5.37pp | +9.15pp | -3.780pp | 6.92pp |
| 12 | 40 | +5.16pp | +7.20pp | -2.035pp | 7.00pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.195pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)

## buffer_k10 — **NOT-SEPARABLE**

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.82pp | +10.72pp | +0.095pp | 3.99pp |
| 3 | 20 | +8.64pp | +8.73pp | -0.085pp | 7.42pp |
| 3 | 40 | +6.51pp | +6.76pp | -0.255pp | 11.65pp |
| 5 | 10 | +11.89pp | +11.12pp | +0.775pp | 3.42pp |
| 5 | 20 | +9.20pp | +9.14pp | +0.055pp | 6.23pp |
| 5 | 40 | +7.78pp | +7.72pp | +0.055pp | 9.71pp |
| 8 | 10 | +11.82pp | +11.27pp | +0.555pp | 2.52pp |
| 8 | 20 | +9.95pp | +9.79pp | +0.160pp | 6.07pp |
| 8 | 40 | +7.55pp | +7.75pp | -0.195pp | 8.44pp |
| 12 | 10 | +10.88pp | +10.91pp | -0.040pp | 2.54pp |
| 12 | 20 | +9.34pp | +9.15pp | +0.185pp | 6.51pp |
| 12 | 40 | +7.63pp | +7.20pp | +0.440pp | 7.04pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.075pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k20 — **NOT-SEPARABLE**

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.60pp | +10.72pp | +0.870pp | 4.40pp |
| 3 | 20 | +9.41pp | +8.73pp | +0.685pp | 7.00pp |
| 3 | 40 | +6.46pp | +6.76pp | -0.300pp | 11.90pp |
| 5 | 10 | +11.76pp | +11.12pp | +0.635pp | 3.70pp |
| 5 | 20 | +9.51pp | +9.14pp | +0.365pp | 6.28pp |
| 5 | 40 | +7.77pp | +7.72pp | +0.045pp | 10.96pp |
| 8 | 10 | +11.53pp | +11.27pp | +0.260pp | 2.09pp |
| 8 | 20 | +9.76pp | +9.79pp | -0.035pp | 6.37pp |
| 8 | 40 | +8.03pp | +7.75pp | +0.275pp | 8.31pp |
| 12 | 10 | +11.11pp | +10.91pp | +0.190pp | 2.87pp |
| 12 | 20 | +9.39pp | +9.15pp | +0.240pp | 5.68pp |
| 12 | 40 | +7.64pp | +7.20pp | +0.450pp | 7.23pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.268pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k02 — **NOT-SEPARABLE**

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.64pp | +10.72pp | -0.085pp | 4.57pp |
| 3 | 20 | +8.57pp | +8.73pp | -0.155pp | 7.28pp |
| 3 | 40 | +6.91pp | +6.76pp | +0.140pp | 10.84pp |
| 5 | 10 | +11.14pp | +11.12pp | +0.020pp | 3.14pp |
| 5 | 20 | +9.11pp | +9.14pp | -0.035pp | 6.49pp |
| 5 | 40 | +7.71pp | +7.72pp | -0.010pp | 9.76pp |
| 8 | 10 | +11.26pp | +11.27pp | -0.015pp | 2.82pp |
| 8 | 20 | +9.88pp | +9.79pp | +0.085pp | 5.94pp |
| 8 | 40 | +7.71pp | +7.75pp | -0.045pp | 8.20pp |
| 12 | 10 | +11.07pp | +10.91pp | +0.155pp | 2.08pp |
| 12 | 20 | +9.11pp | +9.15pp | -0.040pp | 7.21pp |
| 12 | 40 | +7.31pp | +7.20pp | +0.115pp | 7.12pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.013pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k40 — **NOT-SEPARABLE**

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.98pp | +10.72pp | +1.255pp | 3.67pp |
| 3 | 20 | +9.41pp | +8.73pp | +0.680pp | 6.97pp |
| 3 | 40 | +6.29pp | +6.76pp | -0.470pp | 12.16pp |
| 5 | 10 | +12.10pp | +11.12pp | +0.980pp | 4.22pp |
| 5 | 20 | +9.94pp | +9.14pp | +0.800pp | 6.19pp |
| 5 | 40 | +8.06pp | +7.72pp | +0.335pp | 11.47pp |
| 8 | 10 | +11.55pp | +11.27pp | +0.280pp | 2.42pp |
| 8 | 20 | +9.67pp | +9.79pp | -0.120pp | 5.99pp |
| 8 | 40 | +8.40pp | +7.75pp | +0.650pp | 9.07pp |
| 12 | 10 | +11.21pp | +10.91pp | +0.295pp | 2.92pp |
| 12 | 20 | +9.87pp | +9.15pp | +0.720pp | 5.51pp |
| 12 | 40 | +8.30pp | +7.20pp | +1.105pp | 8.00pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.665pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k05_cost20 — **REJECT**

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.03pp | +10.72pp | -2.700pp | 4.73pp |
| 3 | 20 | +7.15pp | +8.73pp | -1.580pp | 7.27pp |
| 3 | 40 | +6.16pp | +6.76pp | -0.610pp | 11.38pp |
| 5 | 10 | +8.93pp | +11.12pp | -2.195pp | 2.96pp |
| 5 | 20 | +7.67pp | +9.14pp | -1.475pp | 6.30pp |
| 5 | 40 | +7.17pp | +7.72pp | -0.555pp | 9.49pp |
| 8 | 10 | +9.08pp | +11.27pp | -2.190pp | 2.83pp |
| 8 | 20 | +8.27pp | +9.79pp | -1.520pp | 5.63pp |
| 8 | 40 | +6.78pp | +7.75pp | -0.970pp | 8.22pp |
| 12 | 10 | +8.96pp | +10.91pp | -1.955pp | 1.93pp |
| 12 | 20 | +7.95pp | +9.15pp | -1.200pp | 6.52pp |
| 12 | 40 | +6.79pp | +7.20pp | -0.400pp | 7.05pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.498pp (floor -0.05pp)
- resolvable share 0.083 (|delta| > the cell's own band; floor 0.50)

## cost0 — **NOT-SEPARABLE**

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.40pp | +10.72pp | +2.680pp | 4.21pp |
| 3 | 20 | +10.22pp | +8.73pp | +1.495pp | 7.34pp |
| 3 | 40 | +7.57pp | +6.76pp | +0.800pp | 10.84pp |
| 5 | 10 | +13.63pp | +11.12pp | +2.515pp | 3.46pp |
| 5 | 20 | +10.59pp | +9.14pp | +1.450pp | 6.70pp |
| 5 | 40 | +8.44pp | +7.72pp | +0.715pp | 9.58pp |
| 8 | 10 | +13.73pp | +11.27pp | +2.465pp | 2.93pp |
| 8 | 20 | +11.20pp | +9.79pp | +1.405pp | 6.31pp |
| 8 | 40 | +8.47pp | +7.75pp | +0.720pp | 8.49pp |
| 12 | 10 | +13.15pp | +10.91pp | +2.240pp | 2.41pp |
| 12 | 20 | +10.44pp | +9.15pp | +1.290pp | 7.34pp |
| 12 | 40 | +7.88pp | +7.20pp | +0.690pp | 7.08pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.427pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

