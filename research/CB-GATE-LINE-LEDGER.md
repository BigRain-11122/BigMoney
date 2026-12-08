# cb_gate 闸线台账：这条线该关还是该留

> 面：`results/cb_gate_line_ledger.json`　证据截止：**2026-12-07**　生成：2026-12-08T07:58:55+08:00
> 判词（机器）：`LINE_CLOSES_NO_WITNESS`

## 一句话

把 14 张已发布的闸面放到同一条判据下（书上有输入 / 臂是规则 / 点估计为正 / 区间下界>0）：**0 个证人**。所以线关——但这张面同时把「书」和「闸」分开算：闸读的那本书留了 19.3 年、7.42% 年化、夏普 0.764、最大回撤 -22.59% 的可读面，关掉的是闸，不是书。

## 判据（先于第一次运行冻结）

* **C1 书上有闸的输入** —— 闸读的是转债便宜度分位（cheapness percentile over the convertible-bond pool (cb_drawdown_anatomy.cheapness_series -> pct_series)）
* **C2 臂是规则** —— face 自己声明为 rule；扫出来的最好那一格不算（r2289）
* **C3 点估计为正**、**C4 配对区间下界 > 0**
* 缺字段一律按不满足计（fail-closed，r2576：从不说不的判据等于永远放行）

## 逐面读数（全部从已发布面读，零手抄）

| face | 臂的读法 | 判词（face 自己的话） | 点估计 | 区间下界 | C1 | C2 | C3 | C4 |
|---|---|---|---:|---:|:-:|:-:|:-:|:-:|
| `cb_injury_insurance` | rule | `COSTS_CAGR_AND_BUYS_NO_SHARPE` | — | — | ✓ | ✓ | · | · |
| `cb_gate_dial` | rule | `THE_MIDDLE_BEATS_BOTH_ENDS` | — | — | ✓ | ✓ | · | · |
| `cb_gate_dial_oos` | rule | `THE_DIAL_IS_NOT_PROVEN` | 0.1106 | -0.1494 | ✓ | ✓ | ✓ | · |
| `cb_gate_dial_perm` | rule | `THE_EDGE_LEANS_ON_THESE_DATES_BUT_DOES_NOT_CLEAR_5_PCT` | — | — | ✓ | ✓ | · | · |
| `cb_gate_x_vol` | best_cell | `AN_INTERIOR_MIX_BEATS_ONLY_ONE_ALONE_ARM` | 0.0539 | -0.0396 | ✓ | · | ✓ | · |
| `cb_gate_x_vol_robust` | best_cell | `THE_EDGE_OVER_A_FLAT_HAIRCUT_SURVIVES_EVERY_DECLARED_PERTURBATION` | 0.0183 | — | ✓ | · | ✓ | · |
| `cb_gate_band_census` | descriptive | `BAND_SIGN_MOST_CELLS_BEAT_UNGATED` | — | — | ✓ | · | · | · |
| `cb_gate_band_walkforward` | best_cell | `WALKFORWARD_NO_BETTER_THAN_RANDOM_PICK` | — | — | ✓ | · | · | · |
| `cb_gate_hysteresis` | best_cell | `HYSTERESIS_CUTS_BOTH_WAYS` | 0.0205 | — | ✓ | · | ✓ | · |
| `cb_gate_band_geometry` | best_cell | `SHAPE_ADDS_BEYOND_LEVEL_IN_MOST_CELLS` | — | — | ✓ | · | · | · |
| `cb_gate_floor_funding` | rule | `SIZING_NEVER_PREFERS_THE_BAND + KILL_WINDOW_IS_1.32PP_WIDE` | — | — | ✓ | ✓ | · | · |
| `cb_gate_floor_terminal` | rule | `NO_BAND_PAYS_FOR_ITSELF` | — | — | ✓ | ✓ | · | · |
| `cb_gate_transfer_audit` | audit | `GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK` | — | — | ✓ | · | · | · |
| `cb_dial_vs_voltarget` | rule | `NOT_SEPARATED_ON_THIS_SAMPLE` | 0.1256 | -0.1310 | ✓ | ✓ | ✓ | · |

计数：臂是规则的 **7** 面 / 点估计为正 **5** 面 / 区间分开 **0** 面 / 全过 **0** 面。

## 最接近开线的那一面，掉在哪一条上

`cb_dial_vs_voltarget`：点估计 **0.1256**、区间下界 **-0.1310** → 没过的判据 **c4_ci_sep**。

也就是说：**方向在、分离不在**。这不是「再多调一点参数就行」——同一本书自己的样本外复核已经把这条档位判成不显著，而下三层（死区/地板/回补）各自又把「年化从来没赢过」「没有一条带子付得起自己」写进了判词。

## 两张书，两个答案

| | 闸自己的书（转债池） | 生产书（nobond_vt08） |
|---|---|---|
| 有闸的输入吗 | **有** | **没有** |
| 资产域 | 1066 codes / 4717 bars（2007-07-12 → 2026-12-07） | — |
| 年化 / 夏普 / 最大回撤 | 7.42% / 0.764 / -22.59% | 11.5% / 1.131 / -10.21% |

第二列那个「没有」是这条线真正的死因：不是闸不够好，是**生产书上没有可以被闸读的那一列**。在它上面调 q、调 keep、加死区、加深地板，都是在给一本没有这列的书装表。

## 决策

* **route A（执行）**：关线归档。代价 0——14 张面留在 `results/` 与 `research/` 里照读，不再新开闸参数面；若将来要重开，先过本面的 `reopener`，不用重读这 14 张卡。
* **route B（未执行）**：立转债策略线的 P1 票需要总经理署名（O-20260930-1620 下放面）。本面不代签——它只把「签之前必须看到的那个证人」写成可复核的一句。

## 复跑

```
python scripts/cb_gate_line_ledger.py           # 重读全部上游面、重写本页
python scripts/cb_gate_line_ledger.py check     # 逐面复核，上游变=STALE
python scripts/cb_gate_line_ledger.py selftest  # 离线夹具（含「能说是」的腿）
```
