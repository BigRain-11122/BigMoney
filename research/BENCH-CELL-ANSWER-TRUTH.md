# 试验场细胞答案真值（磁盘 vs 状态词）

generated 2026-12-20T20:45:23+08:00 · 细胞 43 · CLEAN

读法：状态词由执行器 tick 写，答案由产出者写；两者可以互相说谎。
本面只问磁盘——声明的 `result` 在不在、有没有顶层 verdict。

| 状态 | 数 | 意思 |
|---|---|---|
| RECORDED | 41 | 完成且答案在声明路径上，可打开 |
| RECORDED_NO_VERDICT | 0 | 件在盘上，但件与细胞记录都没有判决词 |
| ANSWER_OFF_PATH | 0 | 有答案但不在声明路径，队列看不见 = 会被重跑 |
| ANSWER_UNRECORDED | 0 | 答案就在声明路径，队列仍说没做完 |
| LAWFUL_SKIP_AS_FAILURE | 0 | 资源拒绝被写成失败，与崩溃无法区分 |
| DONE_UNVERIFIABLE | 0 | 说完成但结果打不开（无法核验的判决） |
| UNRUN | 2 | 真没答案 |

## 结算计划（只出计划，不写队列）

队列 `research/BENCH-QUEUE.json` 是共享面，每 20 分钟有执行器整文件重写；
按仓库写竞争律，读数/第二执行体不得在手飞时改它。计划落
`results/bench_cell_answer_settle_plan.json`，下一轮干净窗按原样应用即可。

- `permit_value_clock_identifiability` → leave_alone：no artifact and no verdict: honestly not answered
- `premium_universe_restore_check` → leave_alone：no artifact and no verdict: honestly not answered

