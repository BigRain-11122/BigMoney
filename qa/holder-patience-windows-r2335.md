# QA · holder-patience windows（r2335·bm-c·2026-11-30）

## 这一轮做的是什么

r2334 把读者的自己那条止损规则塞进 nobond_vt08 的冻结路径里重放，得到一个全长判词
`EVERY_RULE_IN_THE_GRID_COSTS`。全长是 6.9 年的平均，里面套着两本完全不同的书：平盘段
（2020-2023 机械持有 6.15%/年）与快涨段（2024+ 18.98%/年）。止损是买给平盘段的——读者恐慌
的时候正是那一段。所以本轮把**同一张规则网**在预先声明的两个子窗口上重放，每段当成一个新读者
（在该段第一根 bar 买入、高水位从那天起算、年化只按该段自己的 bar 算）。

## 读数（cutoff 2026-11-30，全路径 1673 bar）

| 口径 | 窗口 | 起止 | bar | 机械持有 | 最深回撤 | 触发 | 最差那条 | 判词 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lag0 | is_2020_2023 | 2020-01-03..2023-12-29 | 969 | 6.15% | -8.80% | 4/20 | stop5_never -7.92 pp | EVERY_RULE_IN_THE_GRID_COSTS |
| lag0 | oos_2024_plus | 2024-01-02..2026-11-30 | 704 | 18.98% | -10.21% | 8/20 | stop10_never -15.96 pp | EVERY_RULE_IN_THE_GRID_COSTS |
| lag1 | is_2020_2023 | 2020-01-03..2023-12-29 | 969 | 4.55% | -9.86% | 4/20 | stop5_never -6.32 pp | EVERY_RULE_IN_THE_GRID_COSTS |
| lag1 | oos_2024_plus | 2024-01-02..2026-11-30 | 704 | 18.84% | -9.79% | 4/20 | stop5_never -15.33 pp | EVERY_RULE_IN_THE_GRID_COSTS |

**判词没翻**（`verdict_flips` 两个口径都是 `[]`）：平盘段里 −5% 那条线照样扣 6.3–7.9 pp/年，
所以「拿住」不是靠快涨段撑出来的平均。平盘段最深回撤只有 −8.80%，−10% 及更宽的线一次都没
触发——读者在那一段赔的钱来自「低阈值止盈式止损」（−5% 反复进出），不是来自「止损后踏空」。

## 验证证据

1. `python scripts/etf_book_holder_patience.py selftest` → **23/23 PASS**（新增 5 条：窗口是自己
   的读者〔切片 hold 年化必须等于该切片自己的 hold 年化〕、两窗 bar 数相加等于全长〔不重算一根〕、
   窗口过短必须报 UNMEASURED 并带原因、与全长一致的窗口不许被叫成 flip、与全长不一致的窗口必须被点名）。
2. `python scripts/etf_book_holder_patience.py run` → rc0；控制臂 `CONTROL_REPRODUCED`（重算
   11.3747% vs 已发布 etf_nobond_vt 11.37%，同截止 2026-11-30，差 0.0047pp）。
3. `python scripts/etf_book_holder_patience.py check` → `CHECK OK`（控制臂+20 规则×2 口径+每个
   窗口自身网格算术+窗口判词+flip 列表+页面 marker 块逐字一致）。
4. **负控 1（窗口算术）**：把 lag0/is_2020_2023 的 `stop5_never.gap_pp` 加 5.0 → rc3
   `lag0/is_2020_2023/stop5_never: gap_pp -2.9249 != follower-hold -7.9249`；从备份还原 → rc0。
5. **负控 2（面落后）**：把 `evidence_cutoff` 改成 2026-11-27 → rc3 且同时报
   `upstream results\etf_nobond_vt.json cutoff 2026-11-30 != face cutoff 2026-11-27 (STALE)`
   与 DOC_DRIFT；还原 → rc0。STALE 分支确实会说话（链只对含 STALE 的腿付重跑钱）。
6. 链接线：`Tools/s6_chain_bmc.py` 新增 `holder_patience`（check 0.1s / run 只在 STALE 时付）——
   `--only=holder_patience` **1/1 rc0**（1.4s，未付重跑）；与上游同跑
   `--only=etf_nobond_vt,etf_nobond_ticket,holder_patience` **3/3 rc0**（etf_nobond_vt 重跑 59s 后
   本面控制臂仍 `CONTROL_REPRODUCED`）。
7. 冒烟接线：`smoke_test.py` 新增两条腿（selftest / check），与 etf_book_year_gate 同列。

## 这轮没做（如实）

- 全量冒烟未跑（820 腿约 1170s，超出本窗；上一次全量是 21:11 对端窗的 768/820 PASS）。
- 全链 429 腿未跑；只跑了本轮改动的持仓书三腿 + 三条卫生腿（dualrun ZERO-DRIFT streak 51 /
  attrition CLEAN / py_watermark `insufficient_history`，py 4.3% 但 astock_daily refresh 锁在途
  故不判低水位）。
- CEO 一页纸（`scripts/etf_book_ceo_page.py`）尚未加这一节：它 16.8k 行、自带 475 条自检腿，
  本窗时间不够安全改；下一轮指针=C 位。

## 诚实边界（与面文件同源）

- 分段年化不能相加，也不能与全长年化比大小，只能比判词。
- 窗口读者与全长读者不是同一个人；换起点会改变触发次数与深度。
- 数据/成本/幸存者偏差口径与 r2334 面完全一致，没有新增假设。
