# 四个因子族：这本书的打分面要不要再加人

> 自动生成，勿手改。生成器 `scripts/etf_factor_family_scan.py`，数据面 `results/etf_factor_family_scan.json`。
> 口径：去债宇宙（权益/商品/转债）、20 日调仓、持 5 名、10bp/边、8% 波动目标、**次日开盘成交**（entry_lag=1，唯一可执行口径）。证据截止 2026-12-11。

## 一句话

判词 **SIX_FACES_IS_FINAL**：四族各加一个代表面、一次一族，没有一族把全窗年化抬到 +0.50pp 以上。最好的一族是 **extreme（extreme_freq）**：+0.25pp，夏普 +0.003、最差年 +0.11pp、样本外 +1.29pp 三条副线全绿——它不付代价，但也没到半条线，按预注册判据仍判 NO_GAIN。

## 问题

r2773 证明风险族已饱和（加 return_skew 反而 -2.33pp）。同一个办法逐族重测：路径族（ma_bias_20）、量能族（up_day_ratio）、极值族（extreme_freq）、相对强度族（rs_20_csi300），每一族各加一个代表面到现有六因子里，在唯一可执行口径（次日开盘、8% 波动目标）下有没有哪一族能把全窗年化抬 ≥0.50pp 且夏普不降、最差年不劣化超过 1pp？

为什么一次一族：四族一起加进去是**一本新书**，不是四次测量（r2605「格子的个数不是证据的个数」）。每族只挑一个代表面，各自与同一基线比。

## 四族与代表面

| 族 | 代表面 | 方向 | IC 读数 | 周期数 |
|---|---|---|---|---|
| path | ma_bias_20 | +1 | ma_bias_20_h10 = +0.0300（IR +0.090） | 1602 |
| volume | up_day_ratio | +1 | up_day_ratio_h20 = +0.0282（IR +0.102） | 1592 |
| extreme | extreme_freq | -1 | extreme_freq_h20 = -0.0381（IR -0.111） | 1592 |
| relative_strength | rs_20_csi300 | +1 | rs_20_csi300_h10 = +0.0287（IR +0.084） | 1601 |

## 基线（六因子）与四条臂

| 臂 | 全窗年化 | 夏普 | 最大回撤 | 最差年 | 样本外年化 | 换手 | 判词 |
|---|---|---|---|---|---|---|---|
| 基线（六因子） | 10.35% | 1.019 | -9.86% | 2.78% | 18.75% | 1.07 | — |
| +path（ma_bias_20） | 9.50% | 0.934 | -9.91% | 1.44% | 15.95% | 1.03 | NO_GAIN |
| +volume（up_day_ratio） | 10.10% | 0.979 | -11.51% | 1.74% | 17.80% | 1.05 | NO_GAIN |
| +extreme（extreme_freq） | 10.60% | 1.022 | -11.42% | 2.89% | 20.04% | 1.10 | NO_GAIN |
| +relative_strength（rs_20_csi300） | 9.59% | 0.981 | -9.91% | 3.98% | 14.80% | 1.03 | NO_GAIN |

复现门：基线臂对已发布 `nobond_vt08` 的次日开盘年化 +0.00pp（容差 ±0.01pp）——五条臂量的是同一段面板，不是五个脚本。

## 每条臂过了哪几条线

判据跑之前写死：REPRO ≤0.01pp；H1 全窗年化增益 ≥ +0.50pp；H2 夏普不降；H3 最差年不劣化超过 1.00pp；H4 样本外(2024+)年化不降。

| 族 | 年化增益 | 夏普差 | 最差年差 | 样本外差 | H1 | H2 | H3 | H4 |
|---|---|---|---|---|---|---|---|---|
| path | -0.85pp | -0.085 | -1.34pp | -2.80pp | FAIL | FAIL | FAIL | FAIL |
| volume | -0.25pp | -0.040 | -1.04pp | -0.95pp | FAIL | FAIL | FAIL | FAIL |
| extreme | +0.25pp | +0.003 | +0.11pp | +1.29pp | FAIL | PASS | PASS | PASS |
| relative_strength | -0.76pp | -0.038 | +1.20pp | -3.95pp | FAIL | FAIL | PASS | FAIL |

## 每条臂挪了多少仓

| 族 | 逐日打分秩相关(均值) | 5 名完全相同的决策占比 | 决策点数 |
|---|---|---|---|
| path | 0.922 | 12.9% | 85 |
| volume | 0.992 | 25.9% | 85 |
| extreme | 0.977 | 28.2% | 85 |
| relative_strength | 0.954 | 16.5% | 85 |

决策点个数不是证据个数（r2605）：两条臂日收益几乎同源时，小差额是噪声不是新腿。

## 这条线的状态

**closed: six faces is the final score**。六面打分（mom_12_1 / price_position / drawdown_60 / adx_14 / vol_60 / intraday_range）就此定稿；后续改进只能来自宇宙、成本、执行或资产类别，不再往打分里塞因子。

## 出处

- 因子表：`results/factor_ic.json`（四族代表面的 IC 与周期数见上表）
- 引擎：`scripts/etf_composite_pf.py::build_score`（唯一实现，本页只换符号表）+ `scripts/etf_robust_pf.py::open_to_open_equity`（唯一成交引擎）
- 基线臂：`results/etf_nobond_vt.json` arm `nobond_vt08`，次日开盘年化 0.1035
- 前一条腿（风险族饱和）：`research/ETF_SKEW_SEVENTH_FACTOR.md`
