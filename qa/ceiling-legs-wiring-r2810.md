# r2810 — 两个上限面接进链与冒烟（可验证接线）

日期：2026-12-12T12:5x+08:00　机：bm-c　部门：工程/舰队

## 为什么会有这一轮

r2808（`etf_book_ceiling_print_fragility`）与 r2809（`etf_book_ceiling_flip_calendar`）两轮都在
CONTENTION 窗口里落成，所以它们只写了**新增文件面**：脚本、结果、卡片、QA 都在盘上，但**没有任何
驱动者**——链腿表里没有、冒烟腿里也没有。这与 r2803/r1322 同一族：面写好了，只有人会发现它腐烂。

## 做了什么

1. `Tools/s6_chain_bmc.py` LEGS：在 `etf_book_capital_yield` 之后（同一钱族、且两者都读 census 与
   活票面）插入两条腿，各带 `check` / `run`：
   - `etf_book_ceiling_print_fragility`
   - `etf_book_ceiling_flip_calendar`
   check 的 STALE 自愈、drift 判红语义由两个脚本自己的 `check` 子命令提供（各自已有的
   STALE / CHECK FAILED / CHECK OK 契约），链只按 rc 记账。
2. `smoke_test.py` `_finish()` 腿表：在资本族（`etf_book_capital_yield`）之后同样插入两条。

## 证据

链只跑新腿（`--round 2810 --only=...`）：

```
0 etf_book_ceiling_print_fragility     1.4s CHECK OK ceiling=13,881,650 move=8.28% verdict=CEILING_SITS_ON_A_SHELF
0 etf_book_ceiling_flip_calendar       1.4s CHECK OK ceiling=1388.2 万 binding=159758@2026-08-17 flips=2
```

- 链记录：`results/_r2810bmc_s6_chain.only-etf_book_ceiling_flip_calendar-etf_boo+2-631e18b2.json`
- 链自检：`python Tools/s6_chain_bmc.py --selftest` → 20/20 PASS（插腿后重跑）
- `smoke_test.py` AST 自检通过；全冒烟本轮分离重启
  （`pythonw Tools/run_smoke_detached.py results/_smoke_r2810.out.txt`，起跑时 72/72 PASS）
- 两条腿单独直跑同样 rc0（与链内读数逐字一致）

## 本轮不做的事（如实记）

- 全链 238 腿未整跑：上一轮他宿链 r2806 于 11:44:09 收尾（567 腿），本轮只跑新腿；
  全冒烟与全链同窗会互踩共享面，本轮选冒烟。
- r2809 的轮报存在，但 `state-bm-c.json` 的 `round_no` 停在 2808（那一轮没写回）。本轮把
  `round_no` 直接置 2810（= 本轮的轮号），跳过的 2809 在此登记，避免下一轮把 2810 再用一次。
- orders：119 令 / 380 ack / 差集 0；集团 decisions `1915b1bb5e78460c`（256,527 B）未变 → 零新令零新决策。

## 下一步

冒烟收尾后读 `logs/smoke.log` 与 `results/_smoke_r2810.out.txt` 的 FAIL 行；两条新腿在整链里
的位置等下一轮整跑时确认（本轮的只读证据已给出它们各自的 rc0）。
