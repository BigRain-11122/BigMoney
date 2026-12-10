# 判决里的钱：三本候选的一年集中度（etf_book_year_concentration_money）

证据截止 **2026-12-10**；源面 `results/etf_book_year_gate/YEAR-GATE.json`（asof 2026-12-10T18:41:39+0800）；本金 **1,000,000 元**；年集中线 **70%** 从 `candidate_year_gate.TOP2_SHARE_MAX` 导入。

## 一句话

- nobond_vt08_adopted: best year 2025 at 43.06% is worth 625,950 of the lifetime gain (58.0% of it); -1.74pp on that one year (-24,989 on the capital standing then) flips to a pass — top-2 share now 70.64% against the 70.00% line
- nobond_base: best year 2025 at 53.73% is worth 939,015 of the lifetime gain (55.7% of it); +0.06pp on that one year (976 on the capital standing then) flips to a fail — top-2 share now 69.98% against the 70.00% line
- all_classes_published: best year 2025 at 36.34% is worth 470,376 of the lifetime gain (61.5% of it); -22.07pp on that one year (-283,527 on the capital standing then) flips to a pass — top-2 share now 80.43% against the 70.00% line
- 最薄的那一本是 nobond_base：top-2 份额 69.98% 对 70.00% 的线，只差 0.02pp；换成钱，就是 2025 年那一年只要多印（或少印）0.06pp、当时本金上 976 元，判词就翻面。这不是能力测量，是一次舍入测量。

## 逐本读数

| 书 | 已发布判词 | 全期倍数 | 年化(年桶重算/在印) | 百万本金到 2026-12-10 | 最好一年 | 该年值多少钱 | 占全期总赚 | 到线的距离 | 该距离值多少钱 |
|---|---|---|---|---|---|---|---|---|---|
| nobond_vt08_adopted | CAPACITY_LIMITED | 2.0795× | 11.03% / 11.46% | 2,079,529 | 2025 43.06% | 625,950 | 58.0% | -1.740pp | -24,989 |
| nobond_base | ADMIT | 2.6866× | 15.16% / 15.80% | 2,686,583 | 2025 53.73% | 939,015 | 55.7% | +0.058pp | 976 |
| all_classes_published | CONDITIONAL | 1.7648× | 8.45% / — | 1,764,752 | 2025 36.34% | 470,376 | 61.5% | -22.067pp | -283,527 |

## 去掉最好那一年还剩什么（leave-one-out·百万本金）

**nobond_vt08_adopted**（已发布判词 CAPACITY_LIMITED）

| 去掉哪一年 | 保留比例 | 年化(其余年) | 百万本金剩 | 该年部分年 |
|---|---|---|---|---|
| 2020 | 0.9320 | 11.66% | 1,938,112 | 否 |
| 2021 | 0.9319 | 11.66% | 1,937,812 | 否 |
| 2022 | 0.9724 | 12.45% | 2,022,116 | 否 |
| 2023 | 0.9481 | 11.98% | 1,971,622 | 否 |
| 2024 | 0.8696 | 10.38% | 1,808,423 | 否 |
| 2025 **（最好的一年）** | 0.6990 | 6.43% | 1,453,579 | 否 |
| 2026 | 0.9880 | 12.75% | 2,054,620 | 是 |

**nobond_base**（已发布判词 ADMIT）

| 去掉哪一年 | 保留比例 | 年化(其余年) | 百万本金剩 | 该年部分年 |
|---|---|---|---|---|
| 2020 | 0.7937 | 13.45% | 2,132,376 | 否 |
| 2021 | 0.9131 | 16.13% | 2,453,010 | 否 |
| 2022 | 0.9772 | 17.45% | 2,625,376 | 否 |
| 2023 | 0.9500 | 16.90% | 2,552,145 | 否 |
| 2024 | 0.8823 | 15.47% | 2,370,472 | 否 |
| 2025 **（最好的一年）** | 0.6505 | 9.75% | 1,747,567 | 否 |
| 2026 | 0.9640 | 17.19% | 2,589,838 | 是 |

**all_classes_published**（已发布判词 CONDITIONAL）

| 去掉哪一年 | 保留比例 | 年化(其余年) | 百万本金剩 | 该年部分年 |
|---|---|---|---|---|
| 2020 | 0.8716 | 7.44% | 1,538,178 | 否 |
| 2021 | 0.9784 | 9.53% | 1,726,594 | 否 |
| 2022 | 1.0118 | 10.15% | 1,785,644 | 否 |
| 2023 | 0.9734 | 9.44% | 1,717,854 | 否 |
| 2024 | 0.9266 | 8.54% | 1,635,241 | 否 |
| 2025 **（最好的一年）** | 0.7335 | 4.39% | 1,294,376 | 否 |
| 2026 | 0.9927 | 9.79% | 1,751,789 | 是 |


## 这条线分不分得开「一年书」

判词 **THE_LINE_SEPARATES_ONE_YEAR_DEPENDENCE**

口径：share_of_lifetime_gain（最好一年占全期总赚的比例）对比 top-2 份额是否过线。

| 书 | 最好一年占总赚 | top-2 过线 |
|---|---|---|
| nobond_vt08_adopted | 58.0% | 否 |
| nobond_base | 55.7% | 是 |
| all_classes_published | 61.5% | 否 |

the book that clears the top-2 line also depends least on a single year, so the share line happens to sort the same way -- by 5.83pp on the safe side of the failing range -- and every book in the set still takes at least half its lifetime gain from one year (nobond_vt08_adopted, nobond_base, all_classes_published)

## 诚实话（逐条）
- 货币读数只在写明本金时出现（本面 1,000,000 元，与在册书同种子）；换个本金，全部金额按比例缩放，pp 与倍数不变。
- 最好一年的归因是**乘积的分解**，不与其它年份相加；同一年在 leave-one-out 里的保留比例才是可加的口径，两者不可混读。
- 这本书每本都有一个部分年（本批是 2026），它出现在最好一年或 leave-one-out 时会改变倍数——表里逐行标了「部分年」，没有把它当完整年用。
- 本面不动任何判词：它只重读年门的 top-2 这一行，并把到线的距离换成钱；判词以 YEAR-GATE 为正身。
- 年化有两把尺：在印的是「净值曲线 ÷ bar 数」，本表重算的是「日历年的乘积开 N 次方」，2026 是部分年，所以两者有可见差：nobond_vt08_adopted -0.43pp；nobond_base -0.64pp。倍数与金额用的是年桶这把尺，判词与在印年化以源面为准。

