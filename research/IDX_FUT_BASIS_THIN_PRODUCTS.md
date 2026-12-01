# 薄贴水两个品种：站起身之后还站得住吗（IF/IH）

generated 2026-11-30T08:58:02+0800 ｜ 判词 **GO_SURVIVES_FUNDING_AND_IMPACT**

上游缺口出处：`results/idx_fut_basis_funding_gap.json` 的 limits 原文点名「IF/IH 没跑：它们的贴水更薄，规则是否适用是另一格」。本面用同一套三条链（size 规则 / GC001 资金 / 1M 书冲击）把那一格补上，不新造阈值。

## 复算腿（先证明尺子没歪，再看新数）

| 品种 | 本面净年化 | 已发布净年化 | 差 | 容差 0.02pp |
|---|---|---|---|---|
| IC | +10.76% | +10.76% | +0.0000 | ok |
| IM | +9.99% | +9.99% | +0.0000 | ok |

## 读数

| 品种 | 毛 carry | 净（k=0.3）| 资金 | 冲击 | 成本占毛 | 平均仓位 | 年换手 | 判词 |
|---|---|---|---|---|---|---|---|---|
| IF | +7.59% | +7.32% | +0.09% | +0.16% | +3.23% | 0.5026 | 42.77 | **GO_SURVIVES_FUNDING_AND_IMPACT** |
| IH | +6.42% | +6.09% | +0.09% | +0.23% | +4.91% | 0.5058 | 43.44 | **GO_SURVIVES_FUNDING_AND_IMPACT** |

## 卡上的三条检查（逐条点名，不是一句话判词）

| 品种 | H1 净≥5.0pp | H2 净为正 | H3 成本占毛≤50.0% | 净序列年化波动 | MDE | 目标在分辨率之上 |
|---|---|---|---|---|---|---|
| IF | ok | ok | ok | +2.50% | 1.565pp | ok |
| IH | ok | ok | ok | +2.29% | 1.433pp | ok |

## 资本线

- **IF**：NOT_MEASURED（no account for this contract in results/idx_fut_carry_open_capital.json -- capital line left blank, not guessed）
- **IH**：NOT_MEASURED（no account for this contract in results/idx_fut_carry_open_capital.json -- capital line left blank, not guessed）

## 这张面不说什么

- 资金项按 12% 保证金率与 GC001 年化/365 摊到交易日，与已发布 funding 面同口径；保证金率是卡上冻结值，不是交易所当期公告值。
- IF/IH 的资本首档没有在盘账户，本面留白，不猜。
- 冲击在 1,000,000 元书上定价；更大规模不线性放大（平方根律），本面不复述规模表。

输入：{"timing": "results/idx_fut_basis_timing.json (verdict RULE, IF/IC/IH/IM)", "funding": "results/idx_fut_basis_funding_gap.json (IC/IM, the split this closes)", "impact": "results/bench_impact_curve.json (by_size@1M row, re-priced for IF/IH)", "size_rule": "bench_basis_timing_size.weights (imported, not re-typed)", "repo": "data/repo_daily/GC001.csv"}
