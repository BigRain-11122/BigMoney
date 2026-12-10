# 首年窗口不是这本书的伪影——每一年都在跟着调仓日历动

**轮次** r2736 · bm-c · 2026-12-11T05:27
**问题**：r2576 留下的那一问——2020-01 起跑窗是不是边界伪影？年门的 Y4 判词，是不是由「首年怎么算」决定的？

## 答案

- **FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT**：同一本书改读周年年（从各自起点算 12 个月），三本书的结论都不变（adopted 仍 5/5 越线，另两本仍是混合）。
- **nobond_vt08_adopted**：两种整年口径下五个相位全部越线——首年窗口不是这本书的救命年（published ALL_FAIL / anniversary ALL_FAIL / drop_first ALL_FAIL）
- **nobond_base**：两种整年口径都是混合——这本书的年份形状分不出线内线外，换口径也不换结论（published MIXED / anniversary MIXED / drop_first ALL_FAIL）
- **nobond_vt08_floor_050**：两种整年口径都是混合——这本书的年份形状分不出线内线外，换口径也不换结论（published MIXED / anniversary MIXED / drop_first ALL_FAIL）

## 为什么不是首年的错

- 首年不是最宽的那一年（三本书都是 **FIRST_YEAR_IS_TYPICAL**）：首年相位差 11.3pp，年度相位差中位 11.5pp、最大 20.8pp。
- 每本书里相位差超过 10pp 的年份数：nobond_vt08_adopted 5/7；nobond_base 6/7；nobond_vt08_floor_050 4/7。挪一周调仓日，这一年的收益就能差出十几个百分点——这是路径依赖，不是首年的边界问题。

## 三种读法

| 读法 | 什么意思 |
|---|---|
| published | 相位门今天读的那张表（日历年，首年被各自起点截断） |
| anniversary | 从各相位起点算 12 个月为一年——没有任何日历截断 |
| drop_first | 把首年整年拿掉（敏感性，不是建议） |

### nobond_vt08_adopted

- 判词 **FAILS_ON_BOTH_YEAR_CONVENTIONS**（两种整年口径下五个相位全部越线——首年窗口不是这本书的救命年）
- 复现门：与相位门收据最大偏差 3.90e-05（容差 5e-05，PASS）
- published 与 anniversary 一致；drop_first 与 published 一致

| 相位 | 首年收益 | 周年 Y1 | published | anniversary | drop_first |
|---|---|---|---|---|---|
| 2020-01-01 | 7.30% | 7.30% | 0.7081 FAIL | 0.7051 FAIL | 0.7773 FAIL |
| 2020-01-08 | 6.92% | 9.96% | 0.7713 FAIL | 0.7709 FAIL | 0.8428 FAIL |
| 2020-01-15 | 14.17% | 17.16% | 0.7795 FAIL | 0.8042 FAIL | 1.0164 FAIL |
| 2020-01-22 | 18.24% | 20.07% | 0.7971 FAIL | 0.8833 FAIL | 0.9694 FAIL |
| 2020-01-29 | 14.73% | 16.47% | 0.8238 FAIL | 0.8318 FAIL | 0.9870 FAIL |

- 汇总：published=ALL_FAIL（过 0 / 挂 5）；anniversary=ALL_FAIL（过 0 / 挂 5）；drop_first=ALL_FAIL（过 0 / 挂 5）
- 年度相位差（pp）：2020 11.3  2021 7.2  2022 14.9  2023 11.5  2024 19.4  2025 20.8  2026 7.3

### nobond_base

- 判词 **MIXED_ON_BOTH_YEAR_CONVENTIONS**（两种整年口径都是混合——这本书的年份形状分不出线内线外，换口径也不换结论）
- 复现门：与相位门收据最大偏差 5.00e-05（容差 5e-05，PASS）
- published 与 anniversary 一致；drop_first 与 published 不一致

| 相位 | 首年收益 | 周年 Y1 | published | anniversary | drop_first |
|---|---|---|---|---|---|
| 2020-01-01 | 25.99% | 25.99% | 0.7016 FAIL | 0.6993 PASS | 0.7653 FAIL |
| 2020-01-08 | 26.65% | 34.98% | 0.6658 PASS | 0.6766 PASS | 0.8094 FAIL |
| 2020-01-15 | 42.07% | 47.97% | 0.8364 FAIL | 0.9129 FAIL | 1.2841 FAIL |
| 2020-01-22 | 40.29% | 44.66% | 0.8766 FAIL | 0.9692 FAIL | 0.9340 FAIL |
| 2020-01-29 | 37.04% | 42.17% | 0.8579 FAIL | 0.8652 FAIL | 0.9505 FAIL |

- 汇总：published=MIXED（过 1 / 挂 4）；anniversary=MIXED（过 2 / 挂 3）；drop_first=ALL_FAIL（过 0 / 挂 5）
- 年度相位差（pp）：2020 16.1  2021 4.7  2022 20.6  2023 17.7  2024 32.0  2025 28.1  2026 15.6

### nobond_vt08_floor_050

- 判词 **MIXED_ON_BOTH_YEAR_CONVENTIONS**（两种整年口径都是混合——这本书的年份形状分不出线内线外，换口径也不换结论）
- 复现门：与相位门收据最大偏差 4.60e-05（容差 5e-05，PASS）
- published 与 anniversary 一致；drop_first 与 published 不一致

| 相位 | 首年收益 | 周年 Y1 | published | anniversary | drop_first |
|---|---|---|---|---|---|
| 2020-01-01 | 12.15% | 12.15% | 0.6638 PASS | 0.6605 PASS | 0.7726 FAIL |
| 2020-01-08 | 11.08% | 14.76% | 0.7254 FAIL | 0.7259 FAIL | 0.8279 FAIL |
| 2020-01-15 | 17.76% | 20.82% | 0.7708 FAIL | 0.7923 FAIL | 1.0761 FAIL |
| 2020-01-22 | 20.50% | 22.45% | 0.7990 FAIL | 0.8818 FAIL | 0.9563 FAIL |
| 2020-01-29 | 18.74% | 21.07% | 0.8337 FAIL | 0.8429 FAIL | 0.9842 FAIL |

- 汇总：published=MIXED（过 1 / 挂 4）；anniversary=MIXED（过 1 / 挂 4）；drop_first=ALL_FAIL（过 0 / 挂 5）
- 年度相位差（pp）：2020 9.4  2021 6.5  2022 15.4  2023 11.5  2024 21.2  2025 20.2  2026 7.5

## 怎么用这个读数

- 年门的 Y4 对这本书**不是**「等更多数据」的状态：换整年口径不换结论，换相位才换结论——而相位是设计选择，不是抽样噪声。
- 对 adopted 这本书：两种整年口径都是 5/5 越线，按 r2576 的直接判据（线在不在相位区间里）读 REFUSE，而不是 UNADJUDICABLE。
- 本面不改任何门：年门与相位门的冻结规则原样在役；要动第一条首年口径或供给日历的判词，是另一个决定。

## 限制（照实写）

- 五个相位只跨一个 20-bar 调仓块（0/5/10/15/20 bar），高度相关；「一致」的信息量比五个独立样本低。
- 周年块像日历年一样在年界处断开，链条不是严格可乘的——这是门自己的口径。
- 最后一个周年块是部分年（2026 只到面板截点），按门的口径计入。
- drop_first 对 2020-01-01 那个相位也拿掉了完整的一年——它是敏感性，不是建议。
- 本面不改任何门、线、收据；供给日历仍按冻结规则读相位门。
- 年度和不为正时 top-2 份额没有定义，读作 INCOMPLETE 而不是硬凑一个数。
- 五个相位不是五个未来；这里量的是同一段磁带的路径依赖，不是预测。
