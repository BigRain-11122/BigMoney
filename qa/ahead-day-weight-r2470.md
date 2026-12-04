# QA · r2470 · ahead 24 节的「一个账面日多少钱」面 + 接链

日期：2026-12-04 · 机器：bm-c · 轮：2470 · 承接 r2469 下轮指针（ahead 24 节自带量级）

## 1. 面：`scripts/etf_book_ahead_day_weight.py`

| 检查 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_ahead_day_weight.py selftest` | **9 legs PASS**（rc0） |
| 面生成 | `python scripts/etf_book_ahead_day_weight.py run` | 写入 `results/etf_book_ahead_day_weight.json` rc0，判词 **AHEAD_DAY_HAS_WEIGHT** |
| 逐字重 derive | `python scripts/etf_book_ahead_day_weight.py check` | **OK: re-derives**（rc0） |
| 单腿实跑 | `python Tools/s6_chain_bmc.py --round=2470 --only=etf_book_ahead_day_weight` | **0.1s / rc=0** |
| 链自检 | `python Tools/s6_chain_bmc.py --selftest` | **19/19 PASS** |

前置面（输入）：`results/live_book_section_bars.json`（ahead 24 键 + headline 2026-12-03）、
`docs/live_book/LIVE-BOOK-20261202.json` / `LIVE-BOOK-20261203.json`（逐叶比较，共享 29,375 叶）。

### 控制腿（9 条，逐条证明它会在该说话时说话）

| # | 断言 | 结果 |
|---|---|---|
| 1 | 路径按 `/` 边界匹配：`/cash` 不得吞 `/cash_ladder` | PASS |
| 2 | 钱按 `_cny` 词元认，不只在结尾（`annual_cny_spot` 也算钱） | PASS |
| 3 | 全部叶子相等 → `ALL_IDENTICAL`（量到的零，不是「没测」） | PASS |
| 4 | 两天无共同叶子 → `NOT_COMPARABLE`（不是零） | PASS |
| 5 | 钱/量两桶分开取最大 | PASS |
| 6 | 无 ahead 节 → `NO_AHEAD`（干净页判绿，不判「不可比」） | PASS |
| 7 | 审计 by_key 没标注的键保留成行（bar=None），不得静默丢节 | PASS |
| 8 | 判词随行号走：全等 → `AHEAD_DAY_IS_FLAT` | PASS |
| 9 | 展平穿透列表；运行元数据（schema 等）不当叶子 | PASS |

### 写面过程中自捕两枚（已修，留痕）

1. **钱只按结尾判定会骗人**：首版 `endswith("_cny")` 把 `/cash_ladder/tenors/1/annual_cny_spot`
   归到「非钱」桶，于是「最大非钱移动」印出 **−1,420 元** 这种自相矛盾的读法 → 改 `_cny` 词元 + 控制腿 #2。
2. **自检分母手写会漂**：加第 9 腿后首跑印出 `9/8 PASS` → 去掉手写分母，改 `selftest N legs PASS`。

## 2. 链接线：`Tools/s6_chain_bmc.py`

| 检查 | 结果 |
|---|---|
| 新腿登记位置 | `cost_depth_year` 之后（r2468 腿尾） |
| 腿命令对 | `check` / `run` 两条，耗时 **0.1s**（两已发布文件，零网络零日历） |
| 在飞链冲突 | 2466 链本窗仍在飞（pid 60392，142/469 腿），运行中进程已载入 LEGS，改文本不影响它；新腿只对后续链生效——如实记 |

## 3. 「check 会不会说 STALE」

`check` 把「输入推进」与「同输入算错」分开：**输入推进**（`one_book_day.to` / headline / ahead 数变化）→
印 `STALE:` rc3（链才会付钱重跑）；**同输入数字不等** → 印 `CHECK FAILED:` 且**不带 STALE 字样**（r1850/r1934 律）。
实弹：写完面后连跑两次 `check`，第二次仍 rc0 OK。

## 4. 未做（如实）

- 未把本面的读数印到 CEO 页（`etf_book_ceo_page.py` 为共享面，且在飞链的页面腿与 peer 面重叠；下轮干净窗接）。
- 未新增 smoke 腿登记（`smoke_test.py` 共享面，本轮未改）。
- 全量冒烟未起第二张：轮首 `smoke_reuse_probe` 判 `SMOKE_FINISHED`（835 腿 / 834 过 / 1 红=`etf_book_day_delta`，
  r2469 已重 derive 转绿），r2411 律采信摘要不重跑。
- S6 链其余腿：由在飞 2466 链承载（142/469，mean 40.9s/腿），本轮不并行重跑。
