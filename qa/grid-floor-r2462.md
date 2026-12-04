# QA — 生产复合书的成本常数对不对：把 10 bp/边换成每只票自己的报价栅格（r2462）

产物：`scripts/etf_book_grid_floor.py`（run/check/selftest）· `results/etf_book_grid_floor.json` ·
`research/PREREG-20261204-ETF-BOOK-GRID-FLOOR.md`（先写好再跑，sha256 落面，含 §8 事后披露）·
`research/ETF-BOOK-GRID-FLOOR.md` · `Tools/s6_chain_bmc.py` 一条新腿 · `smoke_test.py` 两条新腿 ·
`scripts/etf_robust_pf.py` 新增 `cost_fn` 钩子（标量路径逐位不变）。

## 要回答的问题

生产候选 `nobond_vt08` 的全部历史读数都算在**一个常数** 10 bp/边（`etf_nobond_vt` 的 `0.0010`）上。
ETF 报价 0.001 元一格：对 0.5 元的票一格 20 bp，对 3 元的票一格 3.3 bp —— 常数把两者当成同一种东西。
r2461 已用「一格 ≤ X bp」关掉 top-200 周四夜，但那是别人的书。本格问：
**在我们要交易的这本书上，常数 10 bp/边是高估还是低估？差多少 pp/年？**

## 做了什么

| file | change |
|---|---|
| `research/PREREG-…-GRID-FLOOR.md` | 冻结 α 机制=无（成本测量面，唯一变化维度=成交单价）；§4 四态判词（含 INDETERMINATE 可测性门）；§5 冻结常量；§6 五条偏差；§8 事后披露 |
| `scripts/etf_robust_pf.py` | `open_to_open_equity(..., cost_fn=)` 新钩子：一次成交的成本可由名字逐笔求和，而非「费率 × 换手」。`cost_fn=None` 标量路径逐位不变；与 `entry_lag` 互斥（显式 raise） |
| `scripts/etf_book_grid_floor.py` | 同一条路径跑三遍生产引擎（零成本 / 常数 / 逐名栅格）；`side_bp_of` 复用 `etf_top200_tick_floor.tick_of`（单源）；`charge()` 可被 selftest 直接驱动；`check` 漂移分类 STALE vs 真缺陷 + 页面块逐字比对 |
| `Tools/s6_chain_bmc.py` | `etf_book_grid_floor`（check/run 对），实测 **50.8s** |
| `smoke_test.py` | 两条腿：selftest（逐名求和/因果读/引擎钩子逐位等同）+ check（面与页重 derive） |
| `research/ETF-BOOK-GRID-FLOOR.md` | 自动渲染块（判词+三口径表+成交名义前 10 名字的栅格） |

## 判决

`ASSUMED_SIDE_COST_COVERS_GRID` —— **常数是保守的，不是高估的**。

| 口径 | 每边 bp | 年成本 pp | CAGR % |
|---|---|---|---|
| 零成本（上界） | 0.00 | 0.00 | +12.93 |
| 常数假设（生产口径） | 10.00 | 1.30 | +11.48 |
| 实测栅格地板（半格 + 1 bp） | **3.53** | 0.46 | +12.42 |

- 84 次重平 / 728 笔成交 / 121 个已定价名字 / 成交名义 **100% 可定价**（读不出一格 0 笔）。
- **这本书历史上成交的名字里，没有一笔比 10 bp 假设更贵**：单边地板最高 **7.77 bp**、最低 1.02 bp；
  最贵的成交集中在 1.28 元（510760，8.96 bp 一格）与 2.2 元档，最便宜的是 9–14 元的黄金/转债 ETF（0.86–2.3 bp）。
- 差额 **0.84 pp/年** 在常数这一侧；地板下 CAGR 高 **0.94 pp**（复利效应），夏普 1.213 vs 1.131、回撤 −10.12% vs −10.21%。

## 控制腿（r1282：守卫必须被证明会说话）

1. **钩子逐位等同**：`cost_fn` 复现常数时的净值曲线与标量路径 `max|Δ| = 0.0`（真引擎上跑，不是论证）。
2. **同一本书**：常数流 CAGR **11.48%** 与发布面 `results/etf_nobond_vt.json` 的 `nobond_vt08` **差 0.000 pp**。
3. selftest 21/21（含因果读腿：决策日之后的价格改动不影响读数；含「不是费率×换手」反证腿；
   含页面块手改一位即红腿）。

## 为什么这条结论和 r2461 不矛盾

两本书的成本结构相反：**要交易的这本书买的是高价 ETF（中位 1.60 元、成交加权 3.5 bp/边），
被关掉的那条线买的是低价/彩票型格子（一格中位 7.88 bp，且 gross 只有 7.66 bp）**。
同一个常数 10 bp 在第一种情况下是 cushion，在第二种情况下掩盖了亏损。

## 未做（如实）

- 地板读数是**乐观界**：一格是价差下界，真实成交常吃多格；冲击仍是 1 bp/边常数，未测盘口深度与规模。
- 成本只进净值、不回改选股；格宽用 250 日窗口估计，除权改价未逐名核查。
- 未跑全量 468 腿链（本轮只跑新腿 + 契约审计面 + 单腿验证）。
