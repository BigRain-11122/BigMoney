# 第七个因子：收益偏度进不进这本书

> 自动生成，勿手改。生成器 `scripts/etf_skew_seventh_factor.py`，数据面 `results/etf_skew_seventh_factor.json`。
> 口径：去债宇宙（权益/商品/转债）、20 日调仓、持 5 名、10bp/边、8% 波动目标、**次日开盘成交**（entry_lag=1，唯一可执行口径）。证据截止 2026-12-11。

## 一句话

判词 **NO_GAIN**：加偏度后全窗年化 -2.33pp（10.35% → 8.02%），夏普 -0.183，最差年 -14.10pp，样本外(2024+) -2.71pp。

## 问题

The book scores six faces. results/factor_ic.json says the 4th-strongest face on the same panel is return_skew_h20 = -0.0462, unused. Does scoring with it (sign -1) make the executable book (next-open, 8% vol target) earn more?

`results/factor_ic.json` 里 return_skew 在 5/10/20 日持有期上的 IC 分别是 -0.0228 / -0.0275 / **-0.0462**；前三个持有期里它都是负号且单调变强。
它与现有六因子不同族：动量/位置/回撤/ADX 读位置与趋势，vol/日内幅度读尺度，偏度读分布形状。

## 两条臂（同引擎、同宇宙、同成交口径）

| | 全窗年化 | 夏普 | 最大回撤 | 最差年 | 样本外年化 | 换手 |
|---|---|---|---|---|---|---|
| 基线（六因子） | 10.35% | 1.019 | -9.86% | 2.78% | 18.75% | 1.07 |
| 加偏度（七因子） | 8.02% | 0.836 | -17.53% | -11.33% | 16.04% | 1.06 |

复现门：基线臂对已发布 `nobond_vt08` 的次日开盘年化 +0.00pp（容差 ±0.01pp）——两条臂量的是同一段面板，不是两个脚本。

## 判据（跑之前写死）

REPRO ≤0.01pp；H1 全窗年化增益 ≥ +0.50pp；H2 夏普不降；H3 最差年不劣化超过 1.00pp；H4 样本外(2024+)年化不降。

| 判据 | 读数 | 过 |
|---|---|---|
| REPRO | 0.0 | PASS |
| H1_cagr_gain_pp | -2.33 | FAIL |
| H2_sharpe_not_lower | -0.183 | FAIL |
| H3_worst_year_pp | -14.1042 | FAIL |
| H4_oos_cagr_not_lower | -0.0271 | FAIL |

## 这条腿到底挪了多少仓

- 逐日打分秩相关（两臂）：均值 **0.896**，最低 -1.000
- 调仓决策点数 85，其中选出的 5 名与基线完全相同占比 **2.4%**
- 决策点个数不是证据个数（r2605）：两臂日收益几乎同源时，小差额是噪声不是新腿。

## 出处

- 因子表：`results/factor_ic.json`（return_skew_h20 = -0.0462，n=1551）
- 引擎：`scripts/etf_composite_pf.py::build_score`（唯一实现，本页只换符号表）+ `scripts/etf_robust_pf.py::open_to_open_equity`（唯一成交引擎）
- 基线臂：`results/etf_nobond_vt.json` arm `nobond_vt08`，次日开盘年化 0.1035
