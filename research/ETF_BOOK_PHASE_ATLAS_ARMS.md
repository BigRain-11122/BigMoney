# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判

面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜基线面：`results/etf_book_phase_atlas.json`（cutoff 2026-12-09）

同日基线网格：格间 spread 4.72pp，格内 band 中位 6.72pp。

**面板一致性：MIXED_WORLDS** — 11 faces priced 2 different panels (432dfe8c, 5faf51a3): per-cell deltas across worlds are world differences, not rule effects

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
| 3 | 10 | +10.68pp | +10.74pp | -0.060pp | 4.87pp |
| 3 | 20 | +8.75pp | +8.86pp | -0.105pp | 7.26pp |
| 3 | 40 | +7.00pp | +6.82pp | +0.190pp | 11.63pp |
| 5 | 10 | +11.49pp | +11.16pp | +0.330pp | 3.10pp |
| 5 | 20 | +9.10pp | +9.16pp | -0.065pp | 6.34pp |
| 5 | 40 | +7.96pp | +7.82pp | +0.140pp | 9.49pp |
| 8 | 10 | +11.62pp | +11.54pp | +0.075pp | 2.93pp |
| 8 | 20 | +9.76pp | +9.98pp | -0.225pp | 5.85pp |
| 8 | 40 | +7.62pp | +7.86pp | -0.245pp | 8.08pp |
| 12 | 10 | +11.19pp | +11.03pp | +0.165pp | 2.01pp |
| 12 | 20 | +9.35pp | +9.32pp | +0.020pp | 6.91pp |
| 12 | 40 | +7.49pp | +7.27pp | +0.220pp | 6.78pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.048pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## cost05 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

5bp/side on the whole grid (half the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.04pp | +10.74pp | +1.305pp | 3.90pp |
| 3 | 20 | +9.56pp | +8.86pp | +0.705pp | 7.17pp |
| 3 | 40 | +7.19pp | +6.82pp | +0.375pp | 11.10pp |
| 5 | 10 | +12.38pp | +11.16pp | +1.225pp | 3.24pp |
| 5 | 20 | +9.88pp | +9.16pp | +0.720pp | 6.71pp |
| 5 | 40 | +8.16pp | +7.82pp | +0.345pp | 9.40pp |
| 8 | 10 | +12.77pp | +11.54pp | +1.230pp | 2.96pp |
| 8 | 20 | +10.62pp | +9.98pp | +0.645pp | 6.34pp |
| 8 | 40 | +8.18pp | +7.86pp | +0.320pp | 8.47pp |
| 12 | 10 | +12.17pp | +11.03pp | +1.145pp | 2.39pp |
| 12 | 20 | +9.95pp | +9.32pp | +0.625pp | 7.36pp |
| 12 | 40 | +7.56pp | +7.27pp | +0.290pp | 6.78pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.675pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

20bp/side on the whole grid (double the production toll)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.12pp | +10.74pp | -2.625pp | 3.66pp |
| 3 | 20 | +7.34pp | +8.86pp | -1.515pp | 7.06pp |
| 3 | 40 | +5.99pp | +6.82pp | -0.825pp | 11.10pp |
| 5 | 10 | +8.61pp | +11.16pp | -2.550pp | 3.07pp |
| 5 | 20 | +7.72pp | +9.16pp | -1.440pp | 6.59pp |
| 5 | 40 | +7.08pp | +7.82pp | -0.730pp | 9.30pp |
| 8 | 10 | +9.12pp | +11.54pp | -2.415pp | 2.80pp |
| 8 | 20 | +8.53pp | +9.98pp | -1.450pp | 6.28pp |
| 8 | 40 | +7.09pp | +7.86pp | -0.765pp | 8.33pp |
| 12 | 10 | +8.82pp | +11.03pp | -2.205pp | 2.32pp |
| 12 | 20 | +8.05pp | +9.32pp | -1.275pp | 7.27pp |
| 12 | 40 | +6.52pp | +7.27pp | -0.750pp | 6.72pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.445pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## cost40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

40bp/side on the whole grid (4x the production toll -- does 'the cadence is quotable' have a toll ceiling, and does the ordering vanish first?)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +3.07pp | +10.74pp | -7.670pp | 3.38pp |
| 3 | 20 | +4.44pp | +8.86pp | -4.415pp | 6.94pp |
| 3 | 40 | +4.41pp | +6.82pp | -2.405pp | 11.10pp |
| 5 | 10 | +3.77pp | +11.16pp | -7.390pp | 2.87pp |
| 5 | 20 | +4.91pp | +9.16pp | -4.260pp | 6.43pp |
| 5 | 40 | +5.67pp | +7.82pp | -2.145pp | 9.16pp |
| 8 | 10 | +4.44pp | +11.54pp | -7.100pp | 2.62pp |
| 8 | 20 | +5.79pp | +9.98pp | -4.190pp | 6.22pp |
| 8 | 40 | +5.67pp | +7.86pp | -2.195pp | 8.13pp |
| 12 | 10 | +4.50pp | +11.03pp | -6.520pp | 2.30pp |
| 12 | 20 | +5.55pp | +9.32pp | -3.770pp | 7.13pp |
| 12 | 40 | +5.16pp | +7.27pp | -2.115pp | 6.64pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -4.225pp (floor -0.05pp)
- resolvable share 0.333 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## buffer_k10 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.10 on every cell (the middle of the family r1325 named as a cost knob; declared in the pool at r1351 before this face existed)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.87pp | +10.74pp | +0.125pp | 3.88pp |
| 3 | 20 | +8.92pp | +8.86pp | +0.065pp | 7.58pp |
| 3 | 40 | +6.46pp | +6.82pp | -0.350pp | 11.72pp |
| 5 | 10 | +11.93pp | +11.16pp | +0.770pp | 3.44pp |
| 5 | 20 | +9.23pp | +9.16pp | +0.065pp | 6.22pp |
| 5 | 40 | +7.86pp | +7.82pp | +0.040pp | 9.71pp |
| 8 | 10 | +12.02pp | +11.54pp | +0.475pp | 2.51pp |
| 8 | 20 | +10.04pp | +9.98pp | +0.065pp | 6.11pp |
| 8 | 40 | +7.63pp | +7.86pp | -0.230pp | 8.11pp |
| 12 | 10 | +11.03pp | +11.03pp | +0.000pp | 2.59pp |
| 12 | 20 | +9.47pp | +9.32pp | +0.145pp | 6.61pp |
| 12 | 40 | +7.65pp | +7.27pp | +0.380pp | 7.01pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.065pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## buffer_k20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.20 on every cell (the strongest arm -- if even this stays inside every cell's band, the buffer family is unmeasurable on this design, not negative)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +11.75pp | +10.74pp | +1.010pp | 4.25pp |
| 3 | 20 | +9.61pp | +8.86pp | +0.750pp | 7.09pp |
| 3 | 40 | +6.54pp | +6.82pp | -0.280pp | 12.10pp |
| 5 | 10 | +11.81pp | +11.16pp | +0.650pp | 3.66pp |
| 5 | 20 | +9.56pp | +9.16pp | +0.400pp | 6.21pp |
| 5 | 40 | +7.80pp | +7.82pp | -0.015pp | 10.85pp |
| 8 | 10 | +11.67pp | +11.54pp | +0.130pp | 2.08pp |
| 8 | 20 | +9.84pp | +9.98pp | -0.140pp | 6.40pp |
| 8 | 40 | +7.96pp | +7.86pp | +0.105pp | 8.08pp |
| 12 | 10 | +11.16pp | +11.03pp | +0.140pp | 2.81pp |
| 12 | 20 | +9.41pp | +9.32pp | +0.085pp | 5.84pp |
| 12 | 40 | +7.66pp | +7.27pp | +0.385pp | 7.14pp |

- cells 12/12 judged
- not-worse share 0.917 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.135pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## buffer_k02 — **NOT-SEPARABLE**

buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same at 0.02 and at 0.20 is flat, not merely small)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +10.64pp | +10.74pp | -0.100pp | 4.48pp |
| 3 | 20 | +8.73pp | +8.86pp | -0.125pp | 7.20pp |
| 3 | 40 | +6.97pp | +6.82pp | +0.155pp | 11.09pp |
| 5 | 10 | +11.24pp | +11.16pp | +0.085pp | 3.12pp |
| 5 | 20 | +9.13pp | +9.16pp | -0.030pp | 6.55pp |
| 5 | 40 | +7.80pp | +7.82pp | -0.010pp | 9.66pp |
| 8 | 10 | +11.51pp | +11.54pp | -0.030pp | 2.88pp |
| 8 | 20 | +10.01pp | +9.98pp | +0.030pp | 6.00pp |
| 8 | 40 | +7.84pp | +7.86pp | -0.020pp | 8.03pp |
| 12 | 10 | +11.18pp | +11.03pp | +0.155pp | 2.20pp |
| 12 | 20 | +9.27pp | +9.32pp | -0.060pp | 7.32pp |
| 12 | 40 | +7.34pp | +7.27pp | +0.070pp | 6.81pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -0.015pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)

## buffer_k40 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real buffer finally has to hurt)

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +12.03pp | +10.74pp | +1.285pp | 3.61pp |
| 3 | 20 | +9.36pp | +8.86pp | +0.500pp | 7.02pp |
| 3 | 40 | +6.12pp | +6.82pp | -0.695pp | 11.90pp |
| 5 | 10 | +12.19pp | +11.16pp | +1.025pp | 4.10pp |
| 5 | 20 | +9.97pp | +9.16pp | +0.810pp | 6.35pp |
| 5 | 40 | +8.07pp | +7.82pp | +0.260pp | 11.19pp |
| 8 | 10 | +11.68pp | +11.54pp | +0.135pp | 2.50pp |
| 8 | 20 | +9.66pp | +9.98pp | -0.315pp | 6.16pp |
| 8 | 40 | +8.30pp | +7.86pp | +0.445pp | 8.96pp |
| 12 | 10 | +11.35pp | +11.03pp | +0.325pp | 2.82pp |
| 12 | 20 | +9.93pp | +9.32pp | +0.605pp | 5.58pp |
| 12 | 40 | +8.32pp | +7.27pp | +1.050pp | 7.96pp |

- cells 12/12 judged
- not-worse share 0.833 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +0.473pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## buffer_k05_cost20 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **REJECT**）

buffer k=0.05 at 20bp/side -- the interaction neither family tested: does a buffer that is harmless at 10bp recover any of the -1.41pp the 20bp toll costs?

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +8.12pp | +10.74pp | -2.620pp | 4.62pp |
| 3 | 20 | +7.33pp | +8.86pp | -1.525pp | 7.16pp |
| 3 | 40 | +6.12pp | +6.82pp | -0.695pp | 11.60pp |
| 5 | 10 | +8.93pp | +11.16pp | -2.230pp | 2.95pp |
| 5 | 20 | +7.71pp | +9.16pp | -1.460pp | 6.23pp |
| 5 | 40 | +7.22pp | +7.82pp | -0.595pp | 9.45pp |
| 8 | 10 | +9.29pp | +11.54pp | -2.255pp | 2.90pp |
| 8 | 20 | +8.37pp | +9.98pp | -1.610pp | 5.70pp |
| 8 | 40 | +6.85pp | +7.86pp | -1.010pp | 8.10pp |
| 12 | 10 | +9.09pp | +11.03pp | -1.935pp | 1.89pp |
| 12 | 20 | +8.10pp | +9.32pp | -1.230pp | 6.74pp |
| 12 | 40 | +6.81pp | +7.27pp | -0.460pp | 6.76pp |

- cells 12/12 judged
- not-worse share 0.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta -1.492pp (floor -0.05pp)
- resolvable share 0.083 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

## cost0 — **WORLDS_NOT_COMPARABLE**

（withheld: if coherent it would read **NOT-SEPARABLE**）

0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, the ordering is bought with the toll and the 10bp reading stands

| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |
|---|---|---|---|---|---|
| 3 | 10 | +13.38pp | +10.74pp | +2.645pp | 3.98pp |
| 3 | 20 | +10.31pp | +8.86pp | +1.460pp | 7.23pp |
| 3 | 40 | +7.58pp | +6.82pp | +0.760pp | 11.11pp |
| 5 | 10 | +13.71pp | +11.16pp | +2.550pp | 3.30pp |
| 5 | 20 | +10.62pp | +9.16pp | +1.450pp | 6.75pp |
| 5 | 40 | +8.52pp | +7.82pp | +0.700pp | 9.44pp |
| 8 | 10 | +14.01pp | +11.54pp | +2.470pp | 3.01pp |
| 8 | 20 | +11.33pp | +9.98pp | +1.350pp | 6.36pp |
| 8 | 40 | +8.54pp | +7.86pp | +0.680pp | 8.52pp |
| 12 | 10 | +13.30pp | +11.03pp | +2.275pp | 2.43pp |
| 12 | 20 | +10.59pp | +9.32pp | +1.265pp | 7.40pp |
| 12 | 40 | +7.91pp | +7.27pp | +0.635pp | 6.80pp |

- cells 12/12 judged
- not-worse share 1.000 (floor 0.80, cell floor -0.15pp)
- median per-cell delta +1.400pp (floor -0.05pp)
- resolvable share 0.000 (|delta| > the cell's own band; floor 0.50)
- label withheld: this arm priced 432dfe8c, the baseline 5faf51a3

