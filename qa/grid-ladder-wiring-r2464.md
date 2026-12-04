# QA — 深度成本梯接链 + 上 CEO 页 r2464

对照 `qa/QA-CHARTER.md` / 本司清单逐项，证据=命令与输出。

r2463 的深度成本梯（`etf_book_grid_ladder`）只落在新增文件面：没进链、没上 CEO 页（当轮同宿主写竞争 rc3）。
本轮是干净轮（竞争探针 rc0 CLEAN），两件欠账一次收口。

| # | 项 | 判据 | 证据 | 结果 |
|---|---|---|---|---|
| 1 | 接线不改判词 | 接链前后读数逐位一致 | 链腿 `--only=etf_book_grid_ladder` → `CHECK OK: k1 3.53 … k3 13.67 … break-even >3 3; verdict=LADDER_ROBUST_TO_THREE_GRIDS`（57.6s） | PASS |
| 2 | 链腿落在正确的面 | 腿名与节名可匹配 | 新增 `("etf_book_grid_ladder", check, run)` 紧跟 `etf_book_grid_floor`；`live_book_section_bars` 把 `grid_ladder` 记到 headline bar `2026-12-03` | PASS |
| 3 | 页面数字从面派生 | 不手抄 0.66 | 块内 `_pp_per_bp = cost_assumed_pp / cost_assumed_bp`；自检 `L244b` 把 `cost_bp_per_grid` 加倍 → 印 `1.32` 且 `0.66` 不在 | PASS |
| 4 | 缺面/漂移不印数 | 面不可信只说「按一格读」 | 自检 `L244c`：`absent` → 含「一格」、不含 `13.67`；`drifted` → 含 `STALE`、不含 `13.67` | PASS |
| 5 | 读者探针覆盖 | 新读者进 `_REAL_FILE_READERS` | 自检 `L245 every published-artifact reader survives its own artifact`（现 20 个读者全活） | PASS |
| 6 | 页面自检全绿 | 全量 selftest | `Summary: 487/487 PASS` | PASS |
| 7 | 页面可重导 | `rebuild` 后节在页面里 | `docs/live_book/LIVE-BOOK-20261203.md` 含「这本书能走多深，才把赚的钱赔回去」节 | PASS |
| 8 | 不重复卖同一测量 | `page_repeat_guard scan` | `4 face(s) scanned, 0 repeated sentence(s)` rc=0 | PASS |
| 9 | 节条面自洽 | `live_book_section_bars check` | `CHECK_OK verdict=PAGE_MIXES_BARS headline=2026-12-03 off=11 unknown=3` | PASS |
| 10 | 契约字面面随链增长 | 链 467→468 后重发 | `chain_contract_word_audit run` → `n_legs 468 / n_writer_legs 209 / 0 permanent red` | PASS |
| 11 | 只改该改的 | 未碰父面/发布面 | 改动：`scripts/etf_book_ceo_page.py`、`Tools/s6_chain_bmc.py`、页面 md/json、节条面、契约字面面 | PASS |

## 读数摘要（cutoff 2026-12-03）

- 判词 **`LADDER_ROBUST_TO_THREE_GRIDS`**；k=1/2/3 = 3.53 / 8.60 / 13.67 bp/边 → CAGR +12.42 / +11.68 / +10.96%。
- 生产常数 10 bp/边 ≈ **2.28 格**；每多走一格 **+5.07 bp/边 = +0.66 pp/年**；保本格数 **> 3**（测程外不外推）。
- 这一节回答的是「这本书能走多深才把赚的钱赔回去」——上表只印了一个常数，读者本来无从判断它有多脆。

## 未做（如实）

- 未做真实单量 → 深度的映射（需要成交回报，仓库无此数据）。
- 未做全量 468 腿链（只跑了新腿 + 受影响的契约字面面 + 节条面；全量冒烟分离启动中）。
