# r2472 QA — 这本书的页面不再落后于它自己的输入（book_page_inputs）

轮次：2472（bm-c）｜日期：2026-12-04｜判据：QA charter「本司清单」项按实跑证据

## 1. 起点（修前实况）

- `results/etf_book_grid_ladder.json` 停在 `generated=2026-12-04T16:16:21` / `evidence_cutoff=2026-12-03`，
  而日线面板已有 12-04 bar → `python scripts/etf_book_grid_ladder.py check` = **rc3 STALE**
  （5 项亚分位差：cost_assumed_pp 1.2986→1.2981、k1 0.4589→0.4587、k2 1.1170→1.1165、k3 1.7750→1.7743、k2.cagr 11.68→11.69）。
- 因此 12-03 那版页面的 `grid_ladder` 节读作 `{"status":"drifted"}` = **页面上一节无法核验**；
  `live_book_section_bars` 把它计入「可催的无日期桶」`n_stamp_missing=1`。

## 2. 本轮做了两件事

### (a) 把阶梯面拉回当天 bar（付费一次 61s）

`python scripts/etf_book_grid_ladder.py run` → rc0，`evidence_cutoff=2026-12-04`，sessions 1676→1677。

| 档 k | 成本/边 | 成本 pp | 年化 | 夏普 |
|---|---|---|---|---|
| 1 | 3.53 bp | 0.4587 | +12.42% | 1.21 |
| 2 | 8.60 bp | 1.1165 | +11.69% | 1.15 |
| 3 | 13.67 bp | 1.7743 | +10.96% | 1.08 |

常数 10 bp/边 ≈ 走 **2.28 格**；保本格数 **>3**（测程外不外推）；「一格就贵过常数」的成交名义 **0.0%**
（121 个已定价名字 / 84 次重平 / 可定价 100%）。**一根 bar 只动第 4 位小数**（成本 0.0002–0.0007pp、年化 ≤0.01pp）——
即阶梯判词不是 bar 敏感的读数，重算只为让页面读得到数。

### (b) 新增探针 `Tools/probe_book_page_inputs.py` + 链腿 `book_page_inputs`（r1907/r2223 形状）

问题形状：书页在链上第 ~233 腿跑，而它印的 68 个上游产物里有 16 个在本趟**更晚**才产出
（futures_sleeve / idle_cash / positions / premium_forward / permission / lot_floor / lookahead …），
于是每一趟落 bar 的链都会留下一张「页头写新 bar、这些节还写上一根」的页面，直到下一次链跑。

探针：读页面 JSON 自己的 `artifact`/`path`/`receipt` 指针（相对或绝对路径都解析），只比 mtime；
`输入新于页面` → 印 **STALE**（带「几个/共几个/最差谁/落后几分钟」）；页面缺失或没有任何在盘输入 → `face missing`；
页面自家 `docs/live_book/` 与页面自身永不计为输入（重建不会把下一趟染红）。

## 3. 验收证据

| 项 | 命令 | 结果 |
|---|---|---|
| 探针自检 | `python Tools/probe_book_page_inputs.py selftest` | **11/11 PASS**（含 3 条负控：一条输入更新→STALE、页面缺失→face missing、输入缺失不计入新鲜） |
| 活页真跑 | `python Tools/probe_book_page_inputs.py check` | **rc3 STALE**：68 个在盘输入里 1 个更新（`results/etf_book_rebalance_permission.json` 落后页 3.8 min）→ 确有量 |
| 付费重建 | `python Tools/probe_book_page_inputs.py run` | **52s**，重画后 `check` = **rc0**（无输入更新；跑两次一致，无自激回环） |
| 新链腿 | `python Tools/s6_chain_bmc.py --only=book_page_inputs` | **0.1s rc0** |
| 链完整性 | `python Tools/s6_chain_bmc.py --selftest` | **19/19 PASS** |
| 页面可读性 | 读 `docs/live_book/LIVE-BOOK-20261204.json` | 77 节、**0 节 drifted/absent/unreadable**；`grid_ladder` = ok on 2026-12-04 |
| 节 bar 审计 | `python scripts/live_book_section_bars.py run` | 77 带日期节 / 62 在页头 12-04 / 15 不在（最旧 width_fit 11-11，按设计）/ **可催的无日期桶 = 0**（`n_stamp_missing=0`、`n_no_writer=0`、`n_unguarded=0`） |

## 4. 未做（如实）

- 未给探针登记 `smoke_test.py` 腿（该文件是共享面，且本机分离冒烟 19:08 起在跑，禁同窗改）。
- 15 节不在页头仍存在，成因是「上游面还没被本趟链刷到」或「按票面那行定价（width_fit）」，不是本轮引入；
  新探针在链尾会把页面与输入对齐一次，下一趟起可读。
- 冒烟本轮读出多枚红（见轮报告），族属「面比链慢一拍 / swap_stack 重写后面陈旧」的既有形态，本轮未逐条修。
