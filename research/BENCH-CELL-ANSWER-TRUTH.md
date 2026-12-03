# 试验场细胞答案真值（磁盘 vs 状态词）

generated 2026-12-03T18:23:51+08:00 · 细胞 33 · NOT_CLEAN

读法：状态词由执行器 tick 写，答案由产出者写；两者可以互相说谎。
本面只问磁盘——声明的 `result` 在不在、有没有顶层 verdict。

| 状态 | 数 | 意思 |
|---|---|---|
| RECORDED | 32 | 完成且答案在声明路径上，可打开 |
| RECORDED_NO_VERDICT | 0 | 件在盘上，但件与细胞记录都没有判决词 |
| ANSWER_OFF_PATH | 1 | 有答案但不在声明路径，队列看不见 = 会被重跑 |
| ANSWER_UNRECORDED | 0 | 答案就在声明路径，队列仍说没做完 |
| LAWFUL_SKIP_AS_FAILURE | 0 | 资源拒绝被写成失败，与崩溃无法区分 |
| DONE_UNVERIFIABLE | 0 | 说完成但结果打不开（无法核验的判决） |
| UNRUN | 0 | 真没答案 |

## 执行器会再烧一次的细胞

- **minute_intraday_momentum_payoff** · state=ANSWER_OFF_PATH · 队列状态=failed · 银行行=queued
  - 答案在别处：`results/minute_intraday_momentum_payoff.json` verdict=NO_EDGE_AFTER_COST cutoff=2026-12-02
  - 最近一次=skip `WAIT_RESOURCE` · seconds=0.0 · reason=DENY_CPU_LOAD: {'ram_free_gb': 24.59, 'cpu_load_pct': 95.9, 'gpu_util_pct': 100, 'vram_used_mb': 7692, 'comfy_running': 1, 'comfy_pending': 1, 'media_cpu_jobs': 1, 'media_ram_gb': 
  - 它决定：(a) 日内动量是否值得单独建车道与继续积累分钟档 (b) 分钟档前向采集的续投判断

## 结算计划（只出计划，不写队列）

队列 `research/BENCH-QUEUE.json` 是共享面，每 20 分钟有执行器整文件重写；
按仓库写竞争律，读数/第二执行体不得在手飞时改它。计划落
`results/bench_cell_answer_settle_plan.json`，下一轮干净窗按原样应用即可。

- `minute_intraday_momentum_payoff` → settle：an answer exists on disk; the queue cannot see it, so the executor will re-run the same question and publish a second answer face

