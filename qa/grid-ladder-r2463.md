# QA — 深度成本梯 r2463（`etf_book_grid_ladder`）

对照 `qa/QA-CHARTER.md` / 本司清单逐项，证据=命令与输出。

| # | 项 | 判据 | 证据 | 结果 |
|---|---|---|---|---|
| 1 | 预注册先于读数 | prereg 文件 mtime 早于 results 生成 | `research/PREREG-20261204-ETF-BOOK-GRID-LADDER.md` 含 §4 判词 + §5 冻结常量 + §0 出场轴，`run` 前面世 | PASS |
| 2 | 出场轴显式 | §0 声明三选一 | §0 = 「①策略自有出场：R20 定期重平 + 8% 波动目标」 | PASS |
| 3 | 因果 | 一格宽度只用决策日之前（含当日）250 根 | 复用 `etf_book_grid_floor.side_bp_of`（其 selftest 因果腿）+ 本面 selftest 无未来读；面板 cutoff 2026-12-03 | PASS |
| 4 | 不含未来数据 | 决策网格与生产引擎同构 | k=1 档复现 r2462 面读数（`k1_minus_floor_face_bp=0.0`、CAGR 差 0.0 pp） | PASS |
| 5 | 控制腿 | 同路径而非另一本书 | 三钉全零：hook==scalar `max|Δ|=0.0`；常数流 CAGR 11.48 == 发布面 `nobond_vt08` 11.48（差 0.000）；k=1 == 地板面 | PASS |
| 6 | 不剔除不美化 | 读不出一格的名字按常数记账并计数 | `unpriced_trades=0`（三档均 0，121 名全可定价，`priced_notional_share=1.0`） | PASS |
| 7 | 面可由字节重导 | `run` 幂等、`check` 逐字比对面 | `selftest 22/22 PASS`；`check` → `CHECK OK … rc=0` | PASS |
| 8 | 手改必红 | 页内数字改一位即红 | selftest `page(hand edit red)` → `page line 9` | PASS |
| 9 | 判词三态可验 | 五分支各一条腿 | `verdict(robust/two/one/none/indet)` 5/5 PASS | PASS |
| 10 | 局限写在前 | prereg §6 五条 + 面 `caveats` 五条 | 两处内容一致，均含「深度按档给」「冲击常数不随 k 增长」「不回改选股」 | PASS |
| 11 | 读数非宣称 | 「保本格数 > 3」不外推 | prereg §4 冻结「不落档内 = 报 > 或 < 边界」，面内 `k_breakeven.rel=">3"` | PASS |
| 12 | 控制面未被触碰 | 不写 `etf_nobond_vt` / 地板面 | 本轮新增文件仅本脚本、prereg、page、results；未改父面与发布面 | PASS |

## 读数摘要（cutoff 2026-12-03）

- 判词 **`LADDER_ROBUST_TO_THREE_GRIDS`**；k=1/2/3 = 3.53 / 8.60 / 13.67 bp/边 → CAGR +12.42 / +11.68 / +10.96%。
- 常数 10 bp/边 ≈ **2.28 格**；每多走一格 **+5.07 bp/边（+0.66 pp/年）**。
- 保本格数 **> 3**（测程外不外推）。

## 未做（如实）

- 未把本面接进 `Tools/s6_chain_bmc.py`（本轮同宿主竞争探针 rc3 CONTENTION，链文件由他宿主在写 → 按 r1907 只落地新增文件面，接线留待干净轮）。
- 未在 CEO 页「这份书做不做」节印出常数 vs 深度（同因，CEO 页是共享面）。
- 未做真实单量 → 深度的映射（需要成交回报，仓库无此数据）。
