# QA — r2715 / etf_book_delivery_arm_excess

面：`scripts/etf_book_delivery_arm_excess.py`
产物：`results/etf_book_delivery_arm_excess.json`、`research/ETF_BOOK_DELIVERY_ARM_EXCESS.md`
证据截止：2026-12-09（组合面板最后一根 bar）

## 1. 问的是什么

r2714 用滚动 24 个月尺子量了**宽度书 N35_R20**（35 名等权、无波动目标），判「全程超额」。
但桌面要下单的不是它，而是生产候选 `nobond_vt08`（去债宇宙、5 名等权、20 日调仓、10bp/边、
8% 波动目标）。本面把同一把尺子搬到**实际交付口径**（收盘决策 → 次日开盘成交，entry_lag=1）上：
「全程超额」是不是一个可以往下传的性质。

## 2. 预注册规则（先写规则，后看数）

| 词 | 判据 |
|---|---|
| ARM_UNADJUDICABLE | 窗口 < 8，或基准缺失 |
| ARM_NO_EXCESS | 窗口超额合计 ≤ 0 |
| ARM_EDGE_THROUGHOUT | 正窗占比 ≥ 0.70 且中位 > 0 且**每个不重叠两年段都为正**（r2605） |
| ARM_IS_A_GIFT | 正窗占比 < 0.50 且最好 5% 窗口占合计 ≥ 0.50 |
| ARM_MIXED | 其余 |

跨臂词：`DELIVERY_HOLDS_LIKE_THE_WIDTH_BOOK` / `DELIVERY_SHAPE_DIFFERS_FROM_WIDTH` /
`DELIVERY_UNADJUDICABLE`（复现门不过 = 不出形状判词）。

滚动机制（`window_ends/annualise/rolling_rows/disjoint_rows/shape_metrics/arm_word/by_year`）
一律 **import** 自 `scripts/etf_book_rolling_excess_shape.py`，不复制——一把尺子一个定义。

## 3. 复现门（r1850 家法：先证明自己是那本已发布的书）

重建的 delivery 曲线必须落在 `results/etf_nobond_vt.json` →
`runs[label=nobond_vt08].caliber` 的 **lag1** 数字上：
发布 10.44% CAGR / 夏普 1.027，重建 10.44% / 1.027，漂移 0.0e+00（读出到发布精度：
cagr 4 位、sharpe 3 位）。lag0 头条 11.46% **不**参与比对——那是没人能成交的口径。

## 4. 读数

| 臂 | 年化 | 夏普 | 最大回撤 | 波动 | 换手 |
|---|---|---|---|---|---|
| delivery（去债+8%波动目标，lag1） | 10.44% | 1.027 | -9.86% | 10.61% | 1.07 |
| no_vt（同宇宙同口径，关掉波动目标） | 15.44% | 0.988 | -16.23% | 16.52% | 1.51 |

对同池等权、滚动 24 个月：

| 臂 | 正窗占比 | 中位 | 中位（20M 上折钱） | 不重叠两年段 |
|---|---|---|---|---|
| delivery | 86% | +8.78pp | 1,756,220 元/年 | **-8.09 / +16.94 / +4.33**（2/3） |
| no_vt | 100% | +11.77pp | 2,353,800 元/年 | +2.38 / +16.94 / +8.89（3/3） |

判词：**DELIVERY_SHAPE_DIFFERS_FROM_WIDTH**。

## 5. 差额的出生地（不是故事，是仓位）

`scale_profile`（diag 逐决策记录波动目标的乘数）：

| 段 | 平均仓位 | 最低仓位 | 该段超额 |
|---|---|---|---|
| 2020-01-03 → 2022-01-28 | 58% | 30% | **-8.09pp** |
| 2022-02-07 → 2024-03-04 | 83% | 46% | +16.94pp |
| 2024-03-05 → 2026-04-02 | 69% | 41% | +4.33pp |
| 全窗 | 70% | 30% | — |

同一段里不控波动的臂是 **+2.38pp**。差额是仓位，不是选股：8% 波动目标在 2020-2022
把这本书平均压在 58%（最低 30%），池子在涨的时候它不是满仓。

## 6. 自检

`python scripts/etf_book_delivery_arm_excess.py selftest` → **6 组 18 腿全过**：
跨臂词机械性（4 腿）、pp→元（3 腿：1pp@20M=200,000 元、None→None、负 pp 为负钱）、
复现门按发布精度读（4 腿：1e-3 拒、0.0013 夏普拒、0.0004 放行）、lag1 读数器（4 腿）、
复现失败必须收回判词（1 腿）、两臂只差一个旋钮（2 腿+顺序）、仓位画像按段裁剪且空段读 None（4 腿）。

`check` 另断言：schema / evidence_cutoff 在位、两臂都 entry_lag=1、delivery 带 8% 而 no_vt 不带、
判词等于「存储的词 + 跨臂规则」推出的词、money 列 == pp × 存储本金（±0.02 元）、
仓位画像覆盖每个不重叠段且值域 [0,1]。

## 7. 冒烟接线

`smoke_test.py` 增两腿（selftest / check），位置在 `etf_book_year_gate` 之后。

## 8. 本面不声称什么

- 不声称宽度书 N35_R20 的形状有问题（r2714 的读数不动）。
- 不声称 8% 波动目标是错的：它的夏普（1.027）高于不控波动（0.988）、回撤小 6.4pp；
  本面只把「它买了什么、卖了什么」放在钱上——买的是回撤，卖的是 2020-2022 那一段超额。
- 不声称超额本身不真：中位 +8.78pp 在 86% 的窗口里成立。
