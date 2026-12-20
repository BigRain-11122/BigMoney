# QA — 被读成 blocked 的格子，答案其实已发布（r2874 · bm-c）

- 日期：2026-12-20（r2874 · bm-c）
- 面：`scripts/bench_blocked_cells_answer_witness.py` → `results/bench_blocked_cells_answer_witness.json` · `research/BENCH-BLOCKED-CELLS-ANSWER-WITNESS.md`
- 新增声明面：`results/bench_permit_value_clock_identifiability.json` · `results/bench_premium_universe_restore_check.json`
- 性质：答案归位（witness，add-only）；不重跑回测，不改判据，不改共享队列/银行。

## 根因

r2873 让 `bench_cell_answer_truth` 认了银行的 `answer.result` 指针、结算 6 格后，队列里还剩 2 格被读成 UNRUN：

| 格 | 队列 status | 银行 | 声明结果路径（不在盘上） |
|---|---|---|---|
| `permit_value_clock_identifiability` | blocked | queued | results/bench_permit_value_clock_identifiability.json |
| `premium_universe_restore_check` | blocked | queued | results/bench_premium_universe_restore_check.json |

两格都不满足 answer_truth 的三类文件名 glob（`results/<id>.json`、`results/bench_<id>.json`、`results/*<id>*.json`），银行也没有 answer 指针。
但答案已经由专用脚本以**自己的名字**发布在盘上：

- `permit_value_clock_identifiability` → `results/etf_book_permit_value_clock.json`（r2785 · verdict `CLOCK_IDENTIFIABLE` · cutoff 2026-12-11）
- `premium_universe_restore_check` → `results/etf_premium_universe_audit.json`（cutoff 2026-12-18）

把 `blocked` 读成「没答」会让执行器重跑已付过钱的问题。

## 本轮做了什么（全部新增文件）

1. 新脚本 `scripts/bench_blocked_cells_answer_witness.py`（CMDS=run/check/selftest；未知词 rc2 先于写盘）：
   - 读 `research/BENCH-QUEUE.json`（只读）取 status=blocked 的格；
   - 按格 config 的 `rule` 匹配声明见证面（WITNESS 表），验证：见证面存在、有顶层 verdict（与 `bench_cell_answer_truth._verdict_readable` 同谓词）、有 evidence_cutoff、**带该格判据要的字段**（`criteria_coverage` 逐项）；
   - 写出该格声明路径的 declared result 面（**只写 provenance，不重抄数字**）；已存在则一字不动、只记录是否一致（幂等）。
2. 两个 declared result 面（新文件）：verdict 照录/现场重算，带 `answered_by` / `producer` / `via`。
3. 新面 `results/bench_blocked_cells_answer_witness.json` + 页 `research/BENCH-BLOCKED-CELLS-ANSWER-WITNESS.md`。

## 读数（实测）

- `run` → `{"verdict": "ALL_BLOCKED_CELLS_HAVE_PUBLISHED_ANSWERS", "blocked": 2, "witnessed": 2, "declared_written": 2, "evidence_cutoff": "2026-12-18"}` rc0
- `permit_value_clock_identifiability` ← **CLOCK_IDENTIFIABLE**（2026-12-11）· C1–C4 字段全覆盖
- `premium_universe_restore_check` ← **UNIVERSE_RESTORED_AT_NEXT_BOARD**（2026-12-18）
  - 题目点名的那场板子（2026-12-14）在盘上 **present=false**；12-11 之后第一张板 = **2026-12-18**
  - n 1509 → 1669 · gained **160** · recoverable **160** · restore share **100.0%**
  - 未回补 1 名 = **159528**（probe 2026-12-12 `source_still_prints=false`，last_seen 2026-11-27）→ `not_printed_now`
  - `two_strikes=false`：修复 2026-12-12 上线（`research/ETF_PREMIUM_UNIVERSE_DECAY.md`），边界之后的首场（12-18）即恢复 160
- 只读复算 answer_truth 的 `classify`（未写盘）：两格都从 **UNRUN → ANSWER_UNRECORDED**
  （`the answer is on the declared path and the queue still calls this 'blocked'`）→ 下一个无竞争窗的 settle 可把两格落成 done。
- `check` → `CHECK OK (2 blocked, 2 witnessed, verdict ALL_BLOCKED_CELLS_HAVE_PUBLISHED_ANSWERS)` rc0；`selftest` **9/9**；`py_compile` rc0

## 自捕（本轮实弹）

首跑把 `two_strikes` 算在了全史上（12-08/12-09 各丢 80 名 = 修复前缺陷本身），产出 `RESTORE_FAILED_TWO_STRIKES`；
该格的失败触发（C3）语义是「**修复后**连续两场未回补」。按 `FIX_LIVE = 2026-12-12` 切边界后重算 → `false`，判词 `UNIVERSE_RESTORED_AT_NEXT_BOARD`。
教训：一个词（two strikes）落在边界错误的一侧就是另一种结论（r1934 同族）。

## 边界（如实）

- **未写** `research/BENCH-QUEUE.json` / `research/WORK-BANK.json`（共享面，20 分钟执行器写；本轮 repo_write_contention rc3 CONTENTION → add-only）。
- 未重跑回测/引擎/权限面；未碰任何既有结果面。
- 12-14 那场板子不在盘上是事实（12-12 ~ 12-17 四个工作日无快照）；本面只如实写 present=false，不补造。
- `FIX_LIVE=2026-12-12` 来自 `research/ETF_PREMIUM_UNIVERSE_DECAY.md`「已落的修法」；若上线日另有正典请改这一常量并重跑。
- S6 链本轮未跑（竞争态），链切片 leg 148+ 的收集留待下轮。
