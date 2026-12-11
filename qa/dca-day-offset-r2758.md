# QA · 换一个月内的注资日，护栏一的答案会不会变（r2758，2026-12-11）

**这一轮交付的是什么**：银行第 32 卡（`research/cells/dca_calendar_day_sensitivity.json` 冻结规格）的答案。第 31 卡已把「照护栏一定投这本书 vs 定投 510300」算成 +15.22% vs −0.11%，但护栏一写的是「每月首个交易日」——若这个边际是那一天的运气，护栏卖的就是日历。本轮按住第 31 卡的每一个参数，只挪月内位置（1/5/10/15/20），交付一张新面 + 一条结论：**月内位置不动答案**。

**判词** `DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER`：五个偏移的中位 IRR 跨度 **0.057pp**（判据 ≤1.0pp）；57 个起投月里**没有一个**出现 >2pp 的最好−最差（判据 ≤30%，实测 0%）；偏移 1 在卡 31 自己的 58 个起点上**逐位复现** 15.2179%（0.00pp）。

## 判据与证据

| 判据 | 证据 | 结果 |
|---|---|---|
| 预注册先于数字 | 规格冻结在 `research/cells/dca_calendar_day_sensitivity.json`（`queued_at` 早于本轮 run；`crit` 三条与脚本 `CRIT` 同义） | PASS |
| 自检全绿 | `python scripts/etf_book_dca_day_offset.py selftest` → **ALL PASS (14 legs)**（偏移 1 == 卡 31 日历逐 bar；偏移 5 落 1/6 而非 1/2、1/7；无编造 bar；同为月份序列；2.0pp 不算 >2pp；中位数而非均值；判词随读数；现金权重 = 1−scale） | PASS |
| 面自洽可从自身读数复判 | `... check` → **CHECK OK** spread=0.06pp gap_share=0.00 starts=57；check 不重算书，只从面内 `starts` 与 `repro.starts` 重推中位、跨度、份额与判词 | PASS |
| 复现已发布读数 | 偏移 1 臂（58 起点）中位 IRR **15.2179%** == `results/etf_book_dca_money_weighted.json` `median_book_irr_pct` **15.2179%**，差 0.00pp（容差 0.05pp） | PASS |
| 不重实现引擎 | 书 = `etf_robust_pf.open_to_open_equity(..., vol_target=0.08, entry_lag=1, diag=[])`；xirr / run_dca / 面板 / 分类 / 修翻转全部 import 卡 31 与既有模块 | PASS |
| 起点全扫不抽样 | 敏感度臂 57 个起投月、复现臂 58 个，全部列在面内 `starts` / `repro.starts` | PASS |
| 现金腿如实印（卡 `judging_notes` 要求） | `cash_path`：注资日 scale 中位 **0.7329**、现金权重 **26.71%**、**78.3%** 的注资进入降杠杆书、样本 6,840 个注资日 | PASS |
| 数据闸 | `evidence_cutoff=2026-12-10`，panel last_bar 同日；翻转修复沿用 `repair_flips` | PASS |
| 接线（不许有孤面） | 链腿 `etf_book_dca_day_offset`（check 0.9s / refresh 全重放）+ 冒烟两腿（selftest / check）本轮登记，实跑 check rc0 | PASS |

## 自捕（第一版就是红的）

第一版用公共起点集（57）算复现，得 15.3313% 对已发布 15.2179%，差 **0.11pp** → `REPRO_DOES_NOT_MATCH_CARD_31`。根因是尺子换了不是书换了：公共集为给偏移 20 留 60 天尾巴去掉了 2024-10 起点。修法=复现腿放回卡 31 的起点集（58），而不是放宽容差；修后 0.00pp。副产物量级：换起点集（0.11pp）比换月内日期（0.06pp）更能移动中位数。
