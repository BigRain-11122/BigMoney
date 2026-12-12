# qa/three-book-units-disclosure-r2824.md — 页面不再只印那个 ¥130

日期：2026-12-12 19:0x +08:00 ｜ 机：bm-c ｜ 轮：2824

## 问题

`research/THREE-BOOK-SIZE-TAPE.md` 上 carry 一行印着「滚动尺金额 ¥113 / 常数尺 ¥131」。
这两个数是把**基差点位**当成日收益率算出来的：carry 序列的日 std 是 22.57 点，乘 √243
再乘 100 就是「35474% 波动」，于是它的权重被压到 0.000131。r2823 的单位面已经回答过
同一列折成收益率值多少钱（¥789,969，6047×），但页面本身仍只印小数——读者不会去翻另一个面。

## 本轮动作（只披露，不换尺）

1. `scripts/three_book_size_tape.py`
   - 新增 `UNITS_FACE` 与 `units_disclosure()`：读单位面，把 `published`/`corrected`
     两个 carry 票据、点数/收益率倍数、对照面自己的 `evidence_cutoff` 一起带出；
     单位面缺失时返回 `status=absent` 而不是抛错。
   - 面部新增 `units_disclosure` 块；md 在金额表下方并排印两个数（含对照面 cutoff）。
   - 自检 +2 腿：L12 缺面诚实缺席（临时把 `UNITS_FACE` 指向不存在路径，不碰盘上真面）；
     L13 在位时两数都带出且 corrected > published。**selftest 14/14**。
2. 重发布：`python scripts/three_book_size_tape.py run` → verdict 不变
   （`ROLLING_RULER_ADDS_LEVERAGE_IN_STRESS`，today etf w=0.4981/0.4442，cagr_gap +1.52pp，
   stress_lev_gap +0.1904）；md 第 15 行印出「789,969 元，不是 131 元（对照面
   results/three_book_size_units.json，2026-12-11 收盘）」。
3. 链点火（r2823 声明「未在真实链跑里点过火」的那一步）：
   `python Tools/s6_chain_bmc.py --only=three_book_size_units`
   → `0 three_book_size_units 54.0s CHECK OK: THE_UNIT_SLIP_IS_A_LEVERAGE_SLIP carry 131 -> 789,969 (6047x) lots=0 perf -0.05pp/-0.0052 lev +0.79`，rc=0。

## 为什么不直接换尺

换口径会让每个权重、每个杠杆读数一起换（杠杆 +0.79 倍是仓位级的变化），那是另一张预注册的事。
本轮的边界是：**页面不许只印一个自己知道是错的单位**，但两臂算术与判词一个字不改。

## 守卫与实况（同轮）

- 冒烟：`SMOKE_FINISHED 959 腿 / 959 PASS / 0 FAIL @18:08:30`（直接采信，未重起）。
- 全链：r2822 的全链仍在飞（`results/_s6_r2822.log`，19:00 已过 idx_fut_carry_decision_face），
  按一面一写手未起第二张；本轮只定向跑 units 一条腿。
- `pool_dualrun_reconcile`：ZERO-DRIFT（751 项，streak 51，cutoff 2026-12-11T10:45）。
- `compute_audit`：`FLAG:pool_starvation,supply_floor`（日历原因：4 候选全在年门内被判负/不可判，
  地板还差 6,205,849，宽度侧 N35_R20 已实测承载 104% 地板）；`py_watermark`：
  `insufficient_history`（窗 n=1，`local_batch_running=true`=全链在跑，非空转）。
- `attrition_ledger_guard scan`：**CLEAN**（4 账本，3 处历史缩行 healed）。
- pre-commit / pre-push 与 `Tools/git-hooks/*` CR 归一后逐字节一致；两个计划任务在册
  （IterationLoop 下次 19:05、LoopWatchdog 19:03；Watchdog 的 S4U 翻转仍因提权失败停在默认 principal）。

## 未做（如实）

- 两臂权重仍按点数口径；换成收益率口径要另开预注册（会改判词与杠杆读数）。
- tape check 的 54s 廉价戳守卫未做（每轮链上约 2 分钟，含 units 的 54s）。
- 67 个冒烟独有面未 triage。
