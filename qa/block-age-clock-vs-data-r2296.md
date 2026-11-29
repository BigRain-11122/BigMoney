# QA 卡 · r2296 · 「这个红是钟老，还是数据老？」

- 产线：金融公司（量化线）· 治理/审查席
- 面：`scripts/block_age_clock_vs_data.py` → `results/block_age_clock_vs_data.json`
- 起因：r2295 下轮指针②「其余四条红块是否同样是『判据问错对象』」。本卡只做其中一条类：板面上所有 `file_fresh` 探针（按文件年龄判新鲜）。

## 问的问题（跑前冻结）

板面用「文件有多老」判新鲜，用的是**墙钟**。可这些产物是从**交易日 bar** 算出来的：周五收盘到周一开盘之间没有任何新 bar，任何重算都只会产出逐位相同的内容。那么：

> 板面上的红，有几个是「重算能修好的」，有几个是「只能靠 touch 文件修好的」？

这两个结果对读者完全不同：前者是该干的活，后者是把红刷绿。

## 尺子（先证尺子再报数）

- 文件年龄 = `st_mtime` 到 now 的小时数（与板面 `age_h()` 同源）。
- 数据滞后 = 面自己印的数据日（`asof`/`ledger_bar`/`evidence_cutoff`… 依优先级取第一个可解析日期）与面板最后一根 bar（`data/daily/sh510300.csv` 自带日期集）之间**面板日历上的 session 数**——不是工作日数、不是天数。
- 七个分类：`CLOCK_ONLY_RED`（钟老、数据齐）/`DATA_STALE`（钟老、数据也落后）/`GREEN_BUT_BEHIND`（钟新、数据落后——沉默的旧）/`GREEN_AT_FRONTIER`/`CUTOFF_UNPRINTED`（面根本没印数据日）/`MISSING_ARTIFACT`/`NOT_THIS_PROBE`。
- 面同时印两个数，**不替读者择一**；`CUTOFF_UNPRINTED` 是最重要的诚实态——年龄是新是旧，从面内容根本判不出来。

## 实弹读数（2026-11-30T00:5x+08:00，面板最后一根 bar = 2026-11-27）

| 块 | 板面 | 文件年龄 | 数据滞后 | 分类 | 面印的数据日键 |
|---|---|---|---|---|---|
| C1_book_positions | **RED** | 38.0h（限 30h） | **0 session** | **CLOCK_ONLY_RED** | `asof`=2026-11-27 |
| C3_capacity | GREEN | 39.1h | 0 | GREEN_AT_FRONTIER | `evidence_cutoff` |
| C4_drawdown_guard | GREEN | 31.3h | 0 | GREEN_AT_FRONTIER | `evidence_cutoff` |
| R4_revalidate | GREEN | 22.9h | 0 | GREEN_AT_FRONTIER | `evidence_cutoff` |
| D5_cb_panel / D7_lane_board / R2_bench_executor / G1_ledger / G3_lesson_loop / G4_ceo_page | GREEN | 5.9~42.3h | 判不出 | **CUTOFF_UNPRINTED**（6 行中 5 行无数据日；D5 42.3h 已超 30h 却判绿——因为它的探针没设上限） | — |

**结论一句话**：板面 10 条 file_fresh 行里，唯一的红（C1）**数据滞后 0**——`asof` 已经是面板最新 bar 2026-11-27，周一到周五之间任何一次重算都只会写出逐位相同的文件；它之所以红，是因为周末没有新 bar，而 24h 节拍 + 30h 容差小于两个交易日之间的 63h 空档。要让它绿，只有两条路：**touch 文件（骗）** 或 **周一开盘后重算（真）**。板面当前无法区分这两条。

**副发现（同轮实测，值得单独记）**：`C4_drawdown_guard` 在我这一轮的第 41 分钟与第 55 分钟两次读数不同——文件 mtime 由 2026-10-31T01:27 跳到 2026-11-28T17:4x，`evidence_cutoff` 由 2026-10-30 前进到 2026-11-27，即**对端宿主在本轮进行中重算了它**（本轮写竞争探针 rc=3，两个 interactive 宿主在跑）。这恰好说明「年龄」是别人能替你改的量，而「数据日」不能。

## 验证证据

- `--selftest` **19/19**。含三条证伪腿：改坏分类必须红；只改 `age_h`（纯钟读数）必须**不**算漂移；`--check` 用面自己的 `generated` 当钟重算（否则「时间过去了」会被误判成「面错了」）。
- 负控（真面实弹）：把 C1 行的 class 手改为 `DATA_STALE` → `--check` rc3 点名 `rows`；重跑 `run` 复原 → `--check` rc0。
- 实弹：`run` rc0，面落 `results/block_age_clock_vs_data.json`；`--check` rc0 逐字复现。

## 修法（未在本轮落地，属共享面，让路窗）

1. 板面 `file_fresh` 探针应改问**数据日**：`lag_sessions == 0` 即视为「已到前沿」，年龄只作附注。这与 r1788/E685「判据要对到产出那个数的那张面」同族——此处错的不是数，是**被问的对象**（文件钟 vs 数据日）。
2. 无数据日的面（本轮 5 条）应先在生产者侧补一个 `evidence_cutoff`/`asof` 字段，否则它们的「新鲜」永远只能靠 mtime 猜。
3. 禁把「touch 文件」当修法：需要一条断言，`mtime` 变了但内容字节（除 `generated`）没变 → 仍判旧（本面 `--check` 的 volatile 剥离逻辑可直接复用）。
