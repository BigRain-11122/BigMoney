# 被读成 blocked 的试验格，答案其实已经发布在别处

> 本页由 `scripts/bench_blocked_cells_answer_witness.py` 生成；表里的数字来自见证面，不手抄。

generated 2026-12-20T21:04:57+08:00 · 队列 research/BENCH-QUEUE.json · blocked 2 格 · witnessed 2 · verdict `ALL_BLOCKED_CELLS_HAVE_PUBLISHED_ANSWERS`

读法：队列里 `blocked` 的 cell，其声明的结果路径 `results/bench_<id>.json` 不存在，
但同一个问题的答案已经由专用脚本以**自己的名字**发布在盘上。
这里做两件事：验证见证面确实带 verdict、带该格判据要的字段；
再把答案**按声明的路径**补一张 provenance 面（只写新文件，不改队列）。
`bench_cell_answer_truth` 下次读到这份声明面就会把它记为 ANSWER_UNRECORDED；
下一个无竞争窗的 settle 步骤即可把队列落成 done。

## permit_value_clock_identifiability

- 队列状态 `blocked` · rule `permit_value_clock` · 声明结果 `results/bench_permit_value_clock_identifiability.json`
- 见证面 `results/etf_book_permit_value_clock.json`（producer `scripts/etf_book_permit_value_clock.py`）
- 判词 `CLOCK_IDENTIFIABLE` · evidence_cutoff `2026-12-11`
- 判据字段覆盖：`{"C1_schedules": true, "C2_value_series": true, "C3_identifiability": true, "C4_minimal_fields": true}`
- 声明面：results/bench_permit_value_clock_identifiability.json（本轮写出=True）

## premium_universe_restore_check

- 队列状态 `blocked` · rule `universe_restore` · 声明结果 `results/bench_premium_universe_restore_check.json`
- 见证面 `results/etf_premium_universe_audit.json`（producer `scripts/etf_premium_universe_audit.py`）
- 判词 `UNIVERSE_RESTORED_AT_NEXT_BOARD` · evidence_cutoff `2026-12-18`
- 判据字段覆盖：`{"universe": true, "sessions": true, "recoveries": true}`
- 声明面：results/bench_premium_universe_restore_check.json（本轮写出=True）
- 见证读数：12-14 那场板子在盘上=False；首张有板 `2026-12-18` n=1669（前一张 `2026-12-11` n=1509）· 回补 160/160（100.0%）· 连续两场未回补=False
- 未回补归因：`{"159528": "source_still_prints=false (probe asof 2026-12-12T02:36:02+0800, last_seen 2026-11-27) -> not_printed_now"}`

## 边界

- 本面**不改** `research/BENCH-QUEUE.json` / `research/WORK-BANK.json`（共享面，执行器 20 分钟一写）。
- 写进的 `results/bench_<id>.json` 是新文件；若同名文件已存在则一字不动，只记录它是否与见证判词一致。
- 判词照录：permit_value_clock 的 `CLOCK_IDENTIFIABLE` 来自 r2785 的见证面；
  universe_restore 的判词由 snap 面板、probe_all 收据与 audit 面现场重算，非手写。

