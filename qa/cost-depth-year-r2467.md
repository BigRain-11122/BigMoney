# QA · r2467 · ETF 复合书「逐年 × 深度」成本矩阵

日期：2026-12-04 · 机器：bm-c · 轮：2467

## 1. 产品面 `scripts/etf_book_cost_depth_year.py`

| 检查 | 命令 | 结果 |
|---|---|---|
| 自检 26 腿 | `python scripts/etf_book_cost_depth_year.py selftest` | **26 legs PASS**（rc0） |
| 面与页逐字重 derive | `python scripts/etf_book_cost_depth_year.py check` | **CHECK OK**（rc0，cutoff 2026-12-04） |
| 面落盘 | `results/etf_book_cost_depth_year.json` | cutoff 2026-12-04 · 1677 bar · 7 年 × 3 档 = 21 格 |
| 页落盘 | `research/ETF-BOOK-COST-DEPTH-YEAR.md` | `COST-DEPTH-YEAR` marker 块由面渲染，手改一位 `check` 即红 |
| 预注册先冻结 | `research/PREREG-20261204-ETF-BOOK-COST-DEPTH-YEAR.md` | 跑前写定 §1–§6，跑后追加 §8（C4 带宽加 0.05 pp 路径漂移余量，已披露） |
| 控制腿 C1 | 常数 10bp 经 `cost_fn` vs 标量路径 | max \|Δ\| = **0.0**（钩子不改引擎） |
| 控制腿 C1' | `side_bp_at(tick_bp_from_side(sb), 1) == sb` | 恒等（k=1 即 r2462 一格规则） |
| 控制腿 C2 | 归集完备（每档） | 84 笔全归年 ×3 档；Σ年 vs 总和 gap ≤ 1.4e-17；无未定价成交 |
| 控制腿 C3 | 每年成本随深度非降 | 0 违规（容差 0.01 pp） |
| 控制腿 C4 | 每 (年,档) `cost_pp_series/cost_pp ∈ [0.95, 1+毛利]` | 0 越界；实测最高只比上界高 **0.0213 pp**（带宽留 0.05 pp） |
| 控制腿 C5 | 同一成交路径重算各档成本 | **路径漂移 = 0.0000 pp ×3 档**（成本不影响选股与权重，三档确为同一条路径） |
| 跨面一致 | vs `results/etf_book_grid_ladder.json` | 同 cutoff 时 Δ = **-0.002 / -0.005 / -0.007 pp**（k=1/2/3）；本面跑到 12-04 后互不可比，面内 `cross_face_ladder.matched` 如实标 false |

### 读数（本面要回答的那句话）

- **没有哪一年被深度做成亏损**（k=1/2/3 全部年份净利为正）——但薄的年份被吃到几乎没有余量。
- 最紧的一格＝**2026（未满年）k=3**：成本 2.22 pp 对毛利 +2.55%，占 **86.9%**，净利只剩 **+0.30%**。
- 同一年的档位台阶：k=1 占 21.6% → k=2 占 54.2% → k=3 占 86.9%——每加一格约多吃掉 33 pp 的当年毛利。
- 另外两个弱年：2023 年 k=3 占 37.3%、2022 年 k=3 占 33.6%；好年（2025 毛利 +44.97%）k=3 只占 3.5%。
- 全窗：毛利 CAGR **+12.93%**；k=1 **12.42%** / k=2 **11.69%** / k=3 **10.96%**（与 r2462/r2463 的 12.42/11.68/10.96 逐位一致），Sharpe 1.213/1.149/1.083，回撤 -10.1/-10.3/-10.4%。
- 判词 **DEPTH_EATS_HALF_A_YEAR**：由 2026 未满年的 k=2/k=3 两格触发（>50%）。k≤3 内没有任何一年翻负，所以不触发 `DEPTH_TURNS_THIN_YEAR_NEGATIVE`。

## 2. 未做（如实）

- 未接进 `Tools/s6_chain_bmc.py`、未印到 CEO 页：轮首竞争探针 **rc3 CONTENTION**（peer pid 6012 同树在写 98 个共享面），按 r1907 同树多宿主律本轮**只落新增文件面**，共享面一处未改。
- 全量冒烟未重跑：轮首探针 **SMOKE_FINISHED 835 腿 / 834 PASS / 1 FAIL**（`etf_book_day_delta`，r2465 已在 14:41 重 derive 并 rc0 复验）；本窗未起第二张（peer 在同树）。
- 本面的 smoke 腿/链腿登记需要改共享面（`smoke_test.py` / `Tools/s6_chain_bmc.py`），留待干净窗。
- 12-04 那一根 bar 是本窗期间才补齐的（前一次 `run` cutoff 2026-12-03，`check` 前已到 12-04），与兄弟面（12-03）差一根 bar 属正常推进，不是分歧。
