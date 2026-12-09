# QA · 宽度年门面（r2686）

对象：`scripts/etf_book_width_year_gate.py` · `results/etf_book_width_year_gate.json` · `research/ETF_BOOK_WIDTH_YEAR_GATE.md`

## 判据与证据

| 项 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 自检 | 8 腿全过 | `python scripts/etf_book_width_year_gate.py selftest` → `selftest 8/8 PASS` | PASS |
| 主运行 | 产物落盘 + 判词 | `run` → `saved ... verdict FLOOR_REACHING_WIDTH_IS_REFUSED_ON_THE_YEARS` | PASS |
| 自一致性 | 产物内每个单元的判词能由自己的 years 重算出来 | `check` → `CHECK OK: FLOOR_REACHING_WIDTH_IS_REFUSED_ON_THE_YEARS \| cells 4 \| cutoff 2026-12-09` | PASS |
| 复现门 | N20_R20 对本谱系宽带前沿的 CAGR/Sharpe 相对漂移 ≤ 0.5% | `repro.rel_drift_max = 0.001577`，`repro.reproduced = true` | PASS |
| 零新阈值 | 年检/容量地板/判词阶梯全部来自 `scripts/candidate_year_gate.py` | 代码 `import ... as G`；`floor_owner` 直接引用该模块常量 | PASS |
| 证据切点 | 顶层 `evidence_cutoff` | `2026-12-09` | PASS |
| 容量口径 | C1 取已发布前沿单元值，不二次推导 | 每单元 `aum_5pct_source = results/etf_capacity_frontier_wide.json::cells[<cell>]` | PASS |

## 未做（诚实）

- 未跑 R40 一族（宽带前沿已给 Sharpe 0.727，不在本问射程）。
- 未改任何生产配置/注册件；本面只产准入读数。
- 未把新腿接进 S6 链（按 r1907/新增文件面纪律，本轮只落新增文件；接链属后续轮，指针已留 state）。
