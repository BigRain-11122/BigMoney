# QA — bench 队列的银行答案盲区（r2873 · bm-c）

- 日期：2026-12-20（r2873 · bm-c）
- 面：`scripts/bench_cell_answer_truth.py` + `scripts/bench_cell_settle_apply.py` → `research/BENCH-QUEUE.json`（6 格结算）
- 落盘：`results/bench_cell_answer_truth.json` · `results/bench_cell_settle_apply.json` · `research/BENCH-CELL-ANSWER-TRUTH.md` · `research/BENCH-CELL-SETTLE.md` · `research/BENCH-STATUS.md`
- 性质：队列/答案面簿记修复，不重跑回测、不改判据。

## 根因

`bench_cell_answer_truth` 判一个格「有没有答案」只认三类文件名 (`results/<id>.json`、`results/bench_<id>.json`、`results/*<id>*.json`)。
6 个格的答案由专用 `etf_book_*` 脚本产出（文件名里没有格 id），银行的 `answer.result` 指向它们、银行状态已是 `answered`，
而队列这边仍是 `blocked/UNRUN`：

| 格 | 银行 verdict | 实际答案面 |
|---|---|---|
| dca_calendar_day_sensitivity | DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER | results/etf_book_dca_day_offset.json |
| execution_line_1pct_vs_5pct | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | results/etf_book_split_fill.json |
| factor_family_saturation | SIX_FACES_IS_FINAL | results/etf_factor_family_scan.json |
| universe_liquidity_gate_width | GATE_WIDTH_IS_NOT_THE_SOURCE | results/etf_book_liquidity_gate_width.json |
| k_rule_vs_ticket_gap_money | GAP_IS_CALIBER | results/etf_book_k_rule_gap_series.json |
| floor_refresh_cadence | GAP_IS_A_FORWARD_LABEL | results/etf_book_floor_refresh_cadence.json |

改前：`bench_cell_answer_truth.py run` → `OFF_PATH 0 · UNRUN 7 · clean=False`（floor_refresh_cadence 之前靠 glob 被认成 OFF_PATH，
其余 6 个读成 UNRUN）。真值面还把 6 个已答问题印成「未运行」，执行器有重跑风险。

## 改法（最小）

- `_alternates(cell_id, root, bank_item=None)`：在三类 glob 之外，再读银行 `answer.result`（仅当文件存在且有顶层 verdict 才计入，
  带 `via: work_bank_answer` 标记）；`classify(...)` / `build(...)` 传入 bank item。
- 自检新增两条腿：银行指针在无文件名匹配时也算答案（ANSWER_OFF_PATH + via）；**负控**=银行指针指向不存在的文件 → 保持 UNRUN。
- 应用走既有 `bench_cell_settle_apply.py`（守卫：队列 120s 未动、bench tick 180s 内未跑、contention CLEAN），未手写队列。

## 验证（实测）

- `python scripts/bench_cell_answer_truth.py --check` → **20/20 legs PASS**（原 18 腿 + 2 新腿）。
- `python scripts/bench_cell_answer_truth.py run` → `RECORDED 41 · UNRUN 2 · queue-blind 0 · re-run risk 0 · clean=True`。
  余 2 格 = `permit_value_clock_identifiability`、`premium_universe_restore_check`（银行仍 `queued`，无 answer 指针；不动）。
- `python scripts/bench_cell_settle_apply.py run` → `settle=6 bank=0 skipped=2 problems=0 applyable_now=True (no blockers)`。
- `python scripts/bench_cell_settle_apply.py apply` → 写入 6 格（status=done、verdict/result 指向真实答案面；`BENCH-STATUS.md` 刷新）。
- `python scripts/bench_cell_settle_apply.py check` → `CHECK OK ... (APPLIED_VERIFIED)` rc0。
- `python scripts/bench_cell_answer_truth.py --quiet` 后再算 → `{'RECORDED': 41, 'UNRUN': 2} clean True`。
- 队列 diff：`research/BENCH-QUEUE.json` 56 行变动（6 格字段），其余 37 格逐字未动。

## 边界（如实）

- 未改 `research/WORK-BANK.json`：银行 `permit_value_clock_identifiability` 至今仍 `queued`（r2785 有结果面 `results/etf_book_permit_value_clock.json`），
  本轮只结算队列侧、不动银行侧；银行翻面列为下轮指针。
- 未在链腿/冒烟腿登记新检查（链本轮在跑）；`bench_cell_answer_truth` 现有链腿行为不变。
- 未触任何判据/引擎/生产面；未跑回测。
- S6 链续跑切片（round 2859 下 leg 148+）同窗分离在跑，未纳入本提交（结果另行入库）。
