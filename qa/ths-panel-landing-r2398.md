# QA · THS 聚合面板落地守卫（r2398 bm-c）

面：`scripts/ths_panel_landing.py` → `results/ths_panel_landing.json`

## 判据

| 项 | 判据 | 实测 |
|---|---|---|
| 自检 | 12 腿全过（含 2 条 15:30 门腿 + 3 条负控腿） | **12/12 PASS** |
| 实跑 | `run` 基于盘上真实日片与 `data/daily/510300.csv` 日历逐会话对齐 | `INCOMPLETE rc=3` |
| 复核 | `check` 从面自己的行重算判词 + 比盘上 digest | `CHECK OK rc=0` |
| 负控① | 抹掉 `holes` 但保留判词 → 必须报自相矛盾 | `CHECK FAILED`（不是 OK，也不是 STALE） |
| 负控② | 掰动 `panel_digest` → 必须报输入移动 | `STALE` |
| 正控 | 同一输入重跑 → 必须 OK | `OK` |

## 本轮实证（这是产品本身）

```
采集器 status.json : cutoff=2026-12-02  complete=true  rows=5218
本面               : 2026-11-06..2026-12-02 共 19 个日历会话，只有 16 片
                     缺 2026-11-18 / 2026-11-23 / 2026-12-01
```

两句话同时为真：`complete` 只陈述**最新那一个 bar**，不陈述轴上有没有洞。
本面把所有既有 gate（file-exists、`complete` 旗标、行数计数）都看得见的东西
再问一遍——**问的是日历，不是面板自己**。

## 已知边界（如实）

- 窗口起点=面板首片（2026-11-06）。首片之前的历史不在射程内，也不该在：
  本面板是前向积累制，回填由采集 gate 的冻结条款禁止。
- `hollow` 判定用中位行数的一半，是粗阈值；它只用来把「0 行/截断片」从
  「文件在=已采」里挑出来，不作为质量判据。
- 本面没有 writer 可以补洞：它只报债不还债。补洞需回填历史页，属采集 gate
  的冻结面（THS_PANEL §2），不在本守卫权限内。
- 未接 S6 链（本轮 contention 未清零、链在飞，按 r1907 只落新增文件面）。
  接线延后：`run` 是目录遍历（<1s），适合做链腿的常规 run。

## 坑（两条，均由自检当场抓出）

1. **无日历时误判「连续」**：首版 `compute_verdict` 只看 holes/hollow，
   日历读不到时窗口退化成「首片..自报 cutoff」，于是 0 洞 = CONTIGUOUS。
   这正是本面要防的那一类（缺尺子读成没问题）。修法=把
   `sessions_expected` 作为显式输入，为 0 即 `UNMEASURABLE rc2`。
2. **收盘前把未来交易日算成应有会话**：`required_session` 首版在
   `today not in cal` 与 `now < 15:30` 两个分支里共用了「`today is None` 则
   不过滤」的写法，结果 14:00 跑时返回日历最后一天（2026-12-03，未来）。
   修法=两个分支各自过滤（收盘前 `< today`，收盘后 `<= today`）。
