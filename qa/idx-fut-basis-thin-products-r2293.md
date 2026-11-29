# QA 卡 — idx_fut_basis_thin_products（r2293 bm-c）

面：`scripts/idx_fut_basis_thin_products.py` → `results/idx_fut_basis_thin_products.json` / `research/IDX_FUT_BASIS_THIN_PRODUCTS.md`
上游：`results/idx_fut_basis_timing.json`（判词 RULE，passing_pairs=IF/IC/IH/IM）、`results/idx_fut_basis_funding_gap.json`（IC/IM 成本面）、`results/bench_impact_curve.json`（1M 书冲击行）、`data/repo_daily/GC001.csv`
证据截止：2026-11-27 ｜ IF/IH 各 9.80 年全窗（与已发布 IC/IM 成本面同窗）

## 1. 本轮问题与答案

`results/idx_fut_basis_funding_gap.json` 的 `limits` 里自己写着第 5 条：
**「IF/IH 没有跑：它们的贴水更薄，规则是否适用是另一格（已发布面同样列着）。」**
而 `results/idx_fut_basis_timing.json` 的判词是 RULE、`passing_pairs = [IF, IC, IH, IM]`——
**规则那一半对 IF/IH 已经有了，成本那一半没有。** 与 r2289 给 IC/IM 补的那一半是同一种缺口。

本轮把这一格补上，用**同一套三条链**，全部 import 不重打：

| 链 | 来源 | 是否重写 |
|---|---|---|
| 仓位规则 weight(k)=clamp((80−pct)/60) | `bench_basis_timing_size.weights` | 否（import） |
| 资金成本（GC001，12% 保证金率，年化/365） | `idx_fut_basis_funding_gap.series_for / funding_series` | 否（import） |
| 冲击（1,000,000 元书那一行，k 网格 0.1/0.3/0.5） | `bench_impact_curve.price_product` | 否（import，只为 IF/IH 重新定价） |

**判词 `GO_SURVIVES_FUNDING_AND_IMPACT`**：卡上三检逐条点名——

| 品种 | 毛 carry | 净（k=0.3） | 资金 | 冲击 | 成本占毛 | H1 净≥5.0pp | H2 净为正 | H3 成本占毛≤50% | 波动 | MDE | 目标>MDE |
|---|---:|---:|---:|---:|---:|---|---|---|---:|---:|---|
| IF | +7.59% | **+7.32%** | +0.09% | +0.16% | +3.23% | ok | ok | ok | 2.50% | 1.565pp | ok |
| IH | +6.42% | **+6.09%** | +0.09% | +0.23% | +4.91% | ok | ok | ok | 2.29% | 1.433pp | ok |

读法：**薄贴水品种的成本占比反而更高**（IF 3.23%、IH 4.91%，对照 IC 2.13%、IM 1.80%）——
不是成本更便宜，恰好相反：IF/IH 的冲击每边 0.16/0.23% 比 IC 的 0.145%、IM 的 0.106% 都更贵
（书小、ADV 也小，参与率不低）。真正让它们过关的是**毛 carry 本来就低但仍高于 5pp 门槛**，
且波动只有 2.5%/2.3%，MDE 1.6/1.4pp 远低于目标——分辨率足够，不是靠噪声过关。

## 2. 复算腿（先证明尺子没歪，再看新数）

同一代码路径回跑 IC/IM，与已发布成本面逐位比：

| 品种 | 本面净年化 | 已发布净年化 | 差 | 容差 0.02pp |
|---|---:|---:|---:|---|
| IC | +10.76% | +10.76% | 0.0000 | ok |
| IM | +9.99% | +9.99% | 0.0000 | ok |

两格 diff 都是 **0.0000pp**（不是「在容差内」，是逐位相等）。所以 IF/IH 的数与已发布面
**可直接并排比较**。若哪天 IC/IM 漂了，`verdict` 会变成
`NOT_COMPARABLE_SAME_PATH_DRIFTS_ON_IC_IM` 并拒绝发布判词（自检第 9 腿钉死）。

## 3. 不说什么（诚实边界）

- **资本线留白**：`results/idx_fut_carry_open_capital.json` 只有 IC/IM 账户，IF/IH 的面写
  `NOT_MEASURED` 而不是猜一个首档金额（自检第 6 腿钉死「无账户不许编」）。
- 保证金率 12% 是卡上冻结值，不是交易所当期公告值；只影响资金项尺度。
- 冲击在 1M 书上定价，更大规模不线性放大（平方根律）。
- carry 是期货减指数，beta 与分红都不计入（与已发布面同口径，没有改进）。
- 本面**没有**新造阈值：三检（5.0pp / 正 / 50%）逐字沿用 r2238 卡。

## 4. 验证证据

- `python scripts/idx_fut_basis_thin_products.py --selftest` → **10/10 PASS**（含双向权重断言、
  「无账户不编数」、pooled 判词三态、以及「尺子漂了就不发布判词」的负控腿）。
- `python scripts/idx_fut_basis_thin_products.py --check` → **rc0**（面与新鲜重算逐字段一致）。
- 复算腿 IC/IM diff = 0.0000pp（见上表）。
- 产物：`results/idx_fut_basis_thin_products.json`（evidence_cutoff 2026-11-27，
  generated 2026-11-29T22:46+08:00）+ `research/IDX_FUT_BASIS_THIN_PRODUCTS.md`。

## 5. 下轮指针

1. 若要真下单 IF/IH，缺的仍是**资本线**（首档需要多少钱、变动保证金 1σ 是多少）——
   这依赖 `idx_fut_carry_open_capital.json` 扩账户，属上游面让路窗动作。
2. IF/IH 的 `paper_basis_timing` 前向纸面还没开（银行里那张卡 status=queued，
   对应的 bench 格若也没跑就是真缺口）。
3. 方法卡候选（共享面让路窗未改）：**当一张已发布面的 limits 自己点名了没跑的品种，
   补那一格时第一件事是拿同路径回跑已发布品种——diff 为 0 才让新数并排，否则新数是另一把尺子。**
