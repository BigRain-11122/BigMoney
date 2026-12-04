# QA · divlowvol live track 的「面在长」被判成漂移（r2450 · bm-c）

**对象**：`scripts/divlowvol_live_track.py`
**日期**：2026-12-04 · 证据截止 2026-12-03
**触发**：链片 r2444 journal 里 `resident_red divlowvol_live_track_check rc=3`（链内常驻红）

## 病根（一行）

`list_age.why_no_new_list` 这句话把「这根 bar 现在有多少只股票有价」写进了文本，而采集器正在往同一根 bar 里逐只写股票 —— 于是 `run` 与 `check` 之间这句话必然不同，`_payload()` 把它算进逐字节核心，任何在采集期间跑的 check 都判 `CHECK_DRIFT rc=3`。面没有错，是面在动（r1861 族）。

## 修法

| 层 | 改动 |
|---|---|
| 核心判据 | `_payload()` 对 `list_age` 只保留确定键（`next_rule_entry` / `rebalance_due` / `awaiting_first_bar` / `panel_last_bar`）；两句进度文案移出逐字节核心 |
| 命名移动 | `cmd_check()` 新增 `LIST_AGE_PROSE_MOVED <keys> (the sentence quotes the filling bar)` 注记，与既有 `COVERAGE_MOVED` / `BENCH_PANEL_MOVED` 同一族：名字印出来，但不判红 |
| 闸不关死 | 同一 `list_age` 里确定键一旦移动（如 `panel_last_bar`）仍返回 3，由自检腿证明 |

## 验收记录

| 项 | 判据 | 结果 |
|---|---|---|
| 自检 | `selftest` 全过 | **40/40**（新增 2 腿：进度句动了读 0 并命名；确定键动了读 3 且不命名） |
| 实弹复检 | `check` rc0 | **CHECK_OK … COVERAGE_MOVED 1575->2075 of 5214 · LIST_AGE_PROSE_MOVED why_no_new_list,why_no_new_list_id** |
| 闸仍会说话 | 篡改 `panel_last_bar` | rc3，无 `LIST_AGE_PROSE_MOVED` 字样 |
| 链腿 | `divlowvol_live_track_check` | 本轮链片在飞（r2444 IN_FLIGHT，本腿已判过）；修改后面本身 rc0，下一轮链跑即绿 |

## 未做/如实

- 链片 r2444 的 journal 里那条 `resident_red` 是修前判定，本轮不动在飞链（r1907 同树律），故 journal 里仍会显示红到该片收口。
- 该面的 smoke 腿归属 `smoke_test.py`（共享面）；本轮未跑全量冒烟（06:55 的 833/833 PASS 是修改前读数，修改后本脚本自检 40/40 已实跑）。
