# r2637 验收：`filter_ab` 格型 + 第一个格（趋势 × 波动闸）

日期 2026-12-09 · 机 bm-c · 判据在跑之前写进 `research/cells/fut_trend_volfilter.json` 的 `crit`，未改线。

## 本轮交付

| 件 | 路径 | 状态 |
|---|---|---|
| 新格型 `filter_ab` | `scripts/bench_generic.py`（`build_mask` + `run_arm(mask=)` + `run_cell` 分支） | 在用 |
| 第一格配置 | `research/cells/fut_trend_volfilter.json` | 冻结 |
| 结果面 | `results/bench_fut_trend_volfilter.json` | 已生成 |
| 可读页 | `research/BENCH-FUT_TREND_VOLFILTER.md` | 已生成 |
| 恒开负控 | `results/bench_fut_trend_volfilter_negctl_on.json` | B 与 A 逐位相等 |
| 恒关负控 | `results/bench_fut_trend_volfilter_negctl_off.json` | B = 0.00 / live 0 |

## 读数（cutoff 2026-12-07 · 4607 bar · 2008-01-09 起 · 10 品种）

| 臂 | 年化 | 夏普 | 最大回撤 | 波动 | 平均在手腿 | 年换手 | MDE |
|---|---|---|---|---|---|---|---|
| A 无闸 | 9.05% | 0.754 | -26.21% | 12.52% | 4.7 | 11.15 | 5.65pp |
| B 波动闸 | 8.36% | 0.790 | -23.18% | 10.93% | 3.6 | 21.50 | 4.93pp |

- 同风险口径（B ×1.1455 拉回 A 的波动）= 9.48% → **同风险差 +0.43pp**
- 预钉线 1.00pp 未达；B 自身 MDE 4.93pp 未达；回撤只削 **11.6%**（预钉线 20%）
- 判词 **FILTER_NO_EFFECT**

## 验收条目

1. **可跑**：`python scripts/bench_generic.py --config research/cells/fut_trend_volfilter.json` rc0（本轮实跑两次，第二次为负控复算）。
2. **判据先于读数**：`min_dd_cut_frac=0.20` / `min_same_risk_gain_pp=1.0` / `min_live_frac=0.5` 写在配置里，配置先于首跑落盘。
3. **掩码因果性**：阈值用 `rolling(...).quantile(q).shift(1)`，`thr` 为 NaN 的暖机段一律放行（两臂持有同一仓位）。
4. **负控两腿**：恒开掩码 → B 与 A 的 9.05/0.754/-26.21/4.7/11.15 逐位相等；恒关掩码 → B 年化 0.00、回撤 0.00、在手腿 0.0。说明掩码真的咬得住，且「无效果」不是「没跑」。
5. **无回归**：既有 `single` 格 `trend_single_IC_long` 重跑，年化 2.99→2.98 的变化与 7 根新 bar（cutoff 2026-11-26→2026-12-07）同源，夏普/回撤逐位不变（0.408 / -18.98）。
6. **记账**：队列 `research/BENCH-QUEUE.json` 增一格（status=done，带判词）；`research/WORK-BANK.json` 该问题回答（answered，带判词与 decides_answered）。

## 诚实边界

- 触发量是「10 个品种 60 日波动率的横截面均值」，是**书的风险代理**，不是书自身实现波动；页面上按代理披露。
- 同风险列是算术（`rescale_ann`）：它说的是「更平静的那本书在原波动下能挣多少」，**不是**说这份杠杆拿得到。
- 本格的 A 臂（9.05%）与 `BENCH-FUT-TREND` 里 ma_cross 的 13.44% 不是同一本书（目标波动与品种集不同），**不可互相引用**。
- 三层判词里 FILTER_NO_EFFECT 的边界是「回撤削减未过线且同风险增益未过线」；本格两项都未过，但换手翻倍是额外的负向读数（页面已在 filter 块单列）。
