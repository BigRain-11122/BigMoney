# QA · r2468 · 「每格多吃」列 + 接链 + 印 CEO 页

日期：2026-12-04 · 机器：bm-c · 轮：2468 · 承接 r2467 未做项

## 1. 面：`scripts/etf_book_cost_depth_year.py`

| 检查 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_cost_depth_year.py selftest` | **32 legs PASS**（26 → 32，新增 6 腿） |
| 面 / 页逐字重 derive | `python scripts/etf_book_cost_depth_year.py run` | 写入面 rc0（cutoff 2026-12-04，判词 DEPTH_EATS_HALF_A_YEAR） |
| 单腿 `check` | `python Tools/s6_chain_bmc.py --round=2468 --only=etf_book_cost_depth_year` | **59.9s / rc=0 / CHECK OK** |
| 预注册 | `research/PREREG-20261204-ETF-BOOK-COST-DEPTH-YEAR.md` §9 | 追加披露节；判词与阈值未动 |

### 新列（本轮主产出）

`row["step"][k] = {share_pp, cost_pp}` 由面自己算（第 k 档占毛利比 − 第 k−1 档），不再靠轮报散文。

| 腿 | 断言 | 结果 |
|---|---|---|
| step: k=1 无前档 | `"1" not in step_pp(row)` | PASS |
| step: 2026 差分精确 | k1→2 = **+32.6**、k2→3 = **+32.6** pp | PASS |
| step: 毛利≤0 年不带 share step | null 不当 0 读 | PASS |
| step: cost 差分 = 绝对 pp | k1→2 = +0.83 pp | PASS |
| render: 印「每格多吃」列 | 列名恰 1 次 | PASS |
| render: 印出差分值 | `k1→2 +23.3`（2022 样例） | PASS |

页侧实测（`research/ETF-BOOK-COST-DEPTH-YEAR.md`）：
`2026（未满年）| +2.55 | 0.55 / 21.6% | 1.39 / 54.2% | 2.22 / 86.9% | k1→2 +32.6 / k2→3 +32.6 |`

## 2. 链接线：`Tools/s6_chain_bmc.py`

| 检查 | 命令 | 结果 |
|---|---|---|
| 链自检 | `python Tools/s6_chain_bmc.py --selftest` | **19/19 PASS**（rc0） |
| 新腿实测 | `--only=etf_book_cost_depth_year` | rc0（见上） |

## 3. CEO 页：`scripts/etf_book_ceo_page.py`

| 检查 | 命令 | 结果 |
|---|---|---|
| 页自检 | `python scripts/etf_book_ceo_page.py selftest` | **489/489 PASS**（新增 L244d/L244e + reader_probe 登记） |
| 页写入 | `python scripts/etf_book_ceo_page.py rebuild` | `LIVE-BOOK-20261203.md` 写入，含新节「薄年遇上深成交」 |
| 节 bar 审计 | `results/live_book_section_bars.json` | `cost_depth_year` 在 **ahead_keys**（按面板 12-04 定价 vs 页面 12-03），节内印「两者不要相减」；未引入新红（behind 11 节为既有 width_fit 等） |

## 4. 未做（如实）

- `live_book_section_bars` 仍是 **PAGE_MIXES_BARS**：behind 11 节（width_fit 停 11-11 等）为既有状态，非本轮引入，未在本轮修。
- 全量冒烟未起第二张（peer 在同树；轮首探针判 PEER_IDLE_ALIVE，r2466 全链 16:50 已由同树宿主跑完且全绿）。
- 未新增 smoke 腿登记（`smoke_test.py` 为共享面，本轮未改）。
