# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-25）

同日基线网格：格间 spread 4.50pp，格内 band 中位 6.84pp。

**面板一致性：MIXED_WORLDS** — 11 faces priced 2 different panels (5b1f09d3, 6ff63f26): per-cell deltas across worlds are world differences, not rule effects

（判词不发布：本表的每个 Δ 都是「同一格、臂减基线」，跨面板相减得到的是世界差，不是规则效应。标签原文保留在 `verdict_if_coherent`；把臂重建到同一面板后自动恢复。）

## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **TOLL_DRAINS**

两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，且没有一格凭自己有把握地涨上去」。

| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |
|---|---|---|---|---|---|---|
| 3 | 10 | +12.01pp | +8.06pp | -3.940pp | 3.94pp | 跌 |
| 3 | 20 | +9.56pp | +7.34pp | -2.225pp | 7.22pp | 跌 |
| 3 | 40 | +7.14pp | +5.97pp | -1.165pp | 11.17pp | 跌 |
| 5 | 10 | +12.38pp | +8.62pp | -3.765pp | 3.21pp | 跌 |
| 5 | 20 | +9.87pp | +7.71pp | -2.160pp | 6.72pp | 跌 |
| 5 | 40 | +8.12pp | +7.05pp | -1.070pp | 9.41pp | 跌 |
| 8 | 10 | +12.77pp | +9.12pp | -3.640pp | 2.99pp | 跌 |
| 8 | 20 | +10.58pp | +8.49pp | -2.090pp | 6.30pp | 跌 |
| 8 | 40 | +8.15pp | +7.07pp | -1.085pp | 8.46pp | 跌 |
| 12 | 10 | +12.10pp | +8.74pp | -3.355pp | 2.38pp | 跌 |
| 12 | 20 | +9.88pp | +7.97pp | -1.900pp | 7.26pp | 跌 |
| 12 | 40 | +7.54pp | +6.50pp | -1.030pp | 6.80pp | 跌 |

- cells 12/12 judged against the baseline grid
- family total -27.43pp, median -2.125pp on the extra 15bp/side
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

## cost05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.01pp | +10.72pp | +1.280pp | 3.94pp |
| 3 | 20 | +9.56pp | +8.73pp | +0.835pp | 7.22pp |
| 3 | 40 | +7.14pp | +6.76pp | +0.375pp | 11.17pp |
| 5 | 10 | +12.38pp | +11.12pp | +1.260pp | 3.21pp |
| 5 | 20 | +9.87pp | +9.14pp | +0.725pp | 6.72pp |
| 5 | 40 | +8.12pp | +7.72pp | +0.400pp | 9.41pp |
| 8 | 10 | +12.77pp | +11.27pp | +1.495pp | 2.99pp |
| 8 | 20 | +10.58pp | +9.79pp | +0.790pp | 6.30pp |
| 8 | 40 | +8.15pp | +7.75pp | +0.400pp | 8.46pp |
| 12 | 10 | +12.10pp | +10.91pp | +1.185pp | 2.38pp |
| 12 | 20 | +9.88pp | +9.15pp | +0.725pp | 7.26pp |
| 12 | 40 | +7.54pp | +7.20pp | +0.340pp | 6.80pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.758pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

## cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.06pp | +10.72pp | -2.660pp | 3.71pp |
| 3 | 20 | +7.34pp | +8.73pp | -1.390pp | 7.12pp |
| 3 | 40 | +5.97pp | +6.76pp | -0.790pp | 11.17pp |
| 5 | 10 | +8.62pp | +11.12pp | -2.505pp | 3.03pp |
| 5 | 20 | +7.71pp | +9.14pp | -1.435pp | 6.57pp |
| 5 | 40 | +7.05pp | +7.72pp | -0.670pp | 9.31pp |
| 8 | 10 | +9.12pp | +11.27pp | -2.145pp | 2.85pp |
| 8 | 20 | +8.49pp | +9.79pp | -1.300pp | 6.25pp |
| 8 | 40 | +7.07pp | +7.75pp | -0.685pp | 8.31pp |
| 12 | 10 | +8.74pp | +10.91pp | -2.170pp | 2.30pp |
| 12 | 20 | +7.97pp | +9.15pp | -1.175pp | 7.17pp |
| 12 | 40 | +6.50pp | +7.20pp | -0.690pp | 6.75pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.345pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

## cost40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +3.00pp | +10.72pp | -7.720pp | 3.41pp |
| 3 | 20 | +4.45pp | +8.73pp | -4.280pp | 6.92pp |
| 3 | 40 | +4.42pp | +6.76pp | -2.345pp | 11.16pp |
| 5 | 10 | +3.78pp | +11.12pp | -7.340pp | 2.80pp |
| 5 | 20 | +4.89pp | +9.14pp | -4.250pp | 6.35pp |
| 5 | 40 | +5.64pp | +7.72pp | -2.085pp | 9.17pp |
| 8 | 10 | +4.45pp | +11.27pp | -6.820pp | 2.69pp |
| 8 | 20 | +5.75pp | +9.79pp | -4.035pp | 6.18pp |
| 8 | 40 | +5.64pp | +7.75pp | -2.110pp | 8.12pp |
| 12 | 10 | +4.43pp | +10.91pp | -6.485pp | 2.24pp |
| 12 | 20 | +5.49pp | +9.15pp | -3.660pp | 7.05pp |
| 12 | 40 | +5.13pp | +7.20pp | -2.060pp | 6.65pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.143pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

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

## buffer_k20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.73pp | +10.72pp | +1.010pp | 4.24pp |
| 3 | 20 | +9.57pp | +8.73pp | +0.845pp | 6.96pp |
| 3 | 40 | +6.55pp | +6.76pp | -0.215pp | 12.01pp |
| 5 | 10 | +11.81pp | +11.12pp | +0.695pp | 3.63pp |
| 5 | 20 | +9.56pp | +9.14pp | +0.425pp | 6.23pp |
| 5 | 40 | +7.78pp | +7.72pp | +0.055pp | 10.81pp |
| 8 | 10 | +11.65pp | +11.27pp | +0.385pp | 2.10pp |
| 8 | 20 | +9.82pp | +9.79pp | +0.035pp | 6.36pp |
| 8 | 40 | +7.96pp | +7.75pp | +0.205pp | 8.07pp |
| 12 | 10 | +11.15pp | +10.91pp | +0.235pp | 2.79pp |
| 12 | 20 | +9.40pp | +9.15pp | +0.255pp | 5.80pp |
| 12 | 40 | +7.64pp | +7.20pp | +0.445pp | 7.16pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.320pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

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

## buffer_k40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.04pp | +10.72pp | +1.320pp | 3.62pp |
| 3 | 20 | +9.38pp | +8.73pp | +0.655pp | 6.98pp |
| 3 | 40 | +6.09pp | +6.76pp | -0.675pp | 11.92pp |
| 5 | 10 | +12.16pp | +11.12pp | +1.040pp | 4.15pp |
| 5 | 20 | +9.96pp | +9.14pp | +0.825pp | 6.35pp |
| 5 | 40 | +8.00pp | +7.72pp | +0.270pp | 11.18pp |
| 8 | 10 | +11.66pp | +11.27pp | +0.395pp | 2.47pp |
| 8 | 20 | +9.64pp | +9.79pp | -0.150pp | 6.02pp |
| 8 | 40 | +8.21pp | +7.75pp | +0.465pp | 8.95pp |
| 12 | 10 | +11.34pp | +10.91pp | +0.425pp | 2.92pp |
| 12 | 20 | +9.92pp | +9.15pp | +0.770pp | 5.55pp |
| 12 | 40 | +8.29pp | +7.20pp | +1.090pp | 7.95pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.560pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

## buffer_k05_cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.10pp | +10.72pp | -2.630pp | 4.66pp |
| 3 | 20 | +7.34pp | +8.73pp | -1.390pp | 7.22pp |
| 3 | 40 | +6.11pp | +6.76pp | -0.655pp | 11.67pp |
| 5 | 10 | +8.96pp | +11.12pp | -2.160pp | 2.93pp |
| 5 | 20 | +7.70pp | +9.14pp | -1.440pp | 6.24pp |
| 5 | 40 | +7.20pp | +7.72pp | -0.530pp | 9.42pp |
| 8 | 10 | +9.30pp | +11.27pp | -1.965pp | 2.89pp |
| 8 | 20 | +8.35pp | +9.79pp | -1.440pp | 5.59pp |
| 8 | 40 | +6.84pp | +7.75pp | -0.905pp | 8.09pp |
| 12 | 10 | +9.02pp | +10.91pp | -1.895pp | 1.87pp |
| 12 | 20 | +8.03pp | +9.15pp | -1.125pp | 6.66pp |
| 12 | 40 | +6.79pp | +7.20pp | -0.400pp | 6.79pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.415pp (floor -0.05pp)
- resolvable share 0.083 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

## cost0 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.35pp | +10.72pp | +2.620pp | 4.03pp |
| 3 | 20 | +10.31pp | +8.73pp | +1.585pp | 7.28pp |
| 3 | 40 | +7.53pp | +6.76pp | +0.760pp | 11.17pp |
| 5 | 10 | +13.70pp | +11.12pp | +2.575pp | 3.27pp |
| 5 | 20 | +10.60pp | +9.14pp | +1.455pp | 6.77pp |
| 5 | 40 | +8.48pp | +7.72pp | +0.755pp | 9.44pp |
| 8 | 10 | +14.01pp | +11.27pp | +2.735pp | 3.04pp |
| 8 | 20 | +11.29pp | +9.79pp | +1.500pp | 6.32pp |
| 8 | 40 | +8.52pp | +7.75pp | +0.765pp | 8.51pp |
| 12 | 10 | +13.23pp | +10.91pp | +2.320pp | 2.40pp |
| 12 | 20 | +10.51pp | +9.15pp | +1.360pp | 7.29pp |
| 12 | 40 | +7.88pp | +7.20pp | +0.690pp | 6.83pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.478pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 6ff63f26, the baseline 5b1f09d3

