# QA — 期货多品种「配对降噪版」趋势（BENCH-NEXT.md 候选 #2，r2872）

- 日期：2026-12-20（r2872 · bm-c · CONTENTION add-only 轮）
- 面：`scripts/bench_fut_pair_trend.py` → `results/bench_fut_pair_trend.json` + `research/BENCH-FUT-PAIR-TREND.md`
- 证据 cutoff：2026-12-18（面板 2008-01-09 → 2026-12-18，10 品种，4616 bar）
- 性质：测量面，不接引擎、不改生产、不交易。

## 问的是什么

`research/BENCH-NEXT.md` 候选 #2 的预判：多空配对（强品种减弱品种）可把趋势书的波动压到
5-6%，MDE 从 ~8.6pp 降到 ~3.5pp，于是 4%/样本外 3% 的目标才有分辨力。本轮把这句话按
bench_core 冻结协议真跑一遍（roll gain 剔除、周频重打、3bp/边、2024-01-01 切分）。

判据（开跑前写死）：
- P1 全期净年化 ≥4%｜P2 样本外(2024+) ≥3%｜P3 前后两半同为正｜P4 剔除最好一年 ≥1%
- P5 随机配对对照 p<0.05（200 次、seed 20261220）
- P6 bench addendum：同 8% 波动下要胜过等风险买入持有 ≥2pp/年

臂（各一条构造，无参数网格）：`pair2`（12m-1m 动量排名，多前 2 / 空后 2，等风险目标 10% 波动，周频重打）；`demean`（sign(score) 等风险权重截面对称去均值）。

## 结果

| 臂 | 判决 | 全期净年化 | 波动 | MDE | 样本外 | 剔除最好年 | 对照 p | 8%波动年化 | 持有(8%) | 差 |
|---|---|---|---|---|---|---|---|---|---|---|
| pair2 | **NO_EDGE** | +6.76% | 16.13% | 14.46pp | +6.62% | +3.55% | 0.01 | 3.35% | 7.11% | −3.76pp |
| demean | **NO_EDGE** | −14.85% | 66.19% | 59.34pp | −6.58% | −10.59% | 0.035 | −1.79% | 7.11% | −8.90pp |
| 等风险买入持有 | — | +12.89% | 14.51% | 13.01pp | +16.35% | — | — | 7.11% | — | — |

## 结论（一句话）

**配对没有买到分辨力**：实测波动 16.13%（不是 5-6%），MDE 14.46pp（不是 3.5pp），
前提不成立 → 两条臂都 NO_EDGE；同波动下 pair2 还跑输等风险持有 3.76pp/年。
「配对降噪」这条候选在现有 sizing 约定下没有兑现，不出线。

## 为什么波动没降到 5-6%（可复用的读法）

共享 sizing 是 target/sqrt(N)/vol、单腿上限 2.0×：低波债券腿（T/TF/TS）先撞上限；且多腿与空腿常落在同一资产类（多股指 / 空债券）上，风险不互消。**按名字配对 ≠ 按 beta 中性**。

## 验证

- `python scripts/bench_fut_pair_trend.py --selftest` → `selftest 6/6 PASS`（配对拓扑 k=2/臂、去均值权重和为 0、零成本净=毛、成本=换手×bp、MDE 单调性、随机配对取样）。
- `python scripts/bench_fut_pair_trend.py` → rc0，`verdict={pair2: NO_EDGE, demean: NO_EDGE}, go_count=0`。
- 同协议同数据源：直接 import `scripts/bench_core.py`（未重写加载/成本/分半逻辑）。
- 缺口（如实记）：对照用的 annualised 是算术均值口径（bench_core 约定），与表的几何 CAGR 在 demean 一只（−97% 回撤）会明显分叉，报告已注明。

## 边界

- 未改任何共享面（worktree 本就有他人脏面）；未重跑 S6 链；未接链腿/冒烟腿（候非 CONTENTION 轮）。
- 不写 `research/BENCH-QUEUE.json`（队列属共享面），本格结论由后续非竞争轮登记。
