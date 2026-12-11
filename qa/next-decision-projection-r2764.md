# QA — 下一次重排落在官方日历之外（r2764）

日期：2026-12-11 · 机器：bm-c · 轮：2764
改动面：`scripts/etf_book_next_decision.py`（+ 推算臂）、`scripts/ceo_live_usage.py`（页面读推算）、`scripts/live_usage_day_words.py`（两条日期 claim 规则）

## 1. 这一轮修的是什么（缺陷，不是新功能）

CEO 每天看的那一页，在「下次什么时候再看」下面那一行从 2026-12-09 起一直是：

> 换成日历日期：**今天不印**——票面自己的下次决策面签名对不上（判定 UNKNOWN·对不上的面：未点名）

「签名对不上」是错的话：三个面（production 票面 / cut permission / swap units）并没有互相矛盾，
真正没答案的是**官方日历只到 2026-12-31**（sina 只发已公布年份），而 20 根网格的下一根落在 2027 年。
读者拿到的是「19 个 bar」和「今天不印」，没有任何可执行的日期，理由还指错了地方。

## 2. 修法

- face 侧（`etf_book_next_decision.py`）：当 `next_grid` 耗尽时，照旧 `verdict=UNKNOWN`、`next_bar=None`
  （官方面没答案这件事不能被推算洗掉），**新增 `projection` 块**：
  - `needed_sessions` = 从 as_of 到下一根网格 bar 的**精确**交易日数（相位算术 `(phase-i) mod rebal`，0 取 rebal）；
  - `covered_sessions` / `missing_sessions` = 官方日历覆盖了几根、还差几根（差多少是算出来的，不是估的）；
  - `date` = 日历尾之后按「周一至周五、减去已公布的固定休市日」走 `missing_sessions` 根的**最早**日期；
  - `assumed_closures` = 用到的固定休市（当前只有 `2027-01-01` 元旦），随件披露；
  - `later_if_one_more_closure` = 再多一个未公布休市后的下一位；
  - 方向律写死在 note 里：**推算只会后移，不会提前**（未公布休市只会把日期往后推）。
- 页面侧（`ceo_live_usage.py`）：`_next_decision_face` 原样搬运 `projection`（页面不自己算步进——第二套网格实现
  正是 r1822/r1823 花两轮删掉的东西）；打印分支只在 `verdict=UNKNOWN` 且**没有**任何 `wrong_claims/off_grid_claims`
  时启用，且句子里写明「这是推算不是官方日期」。
- 日期 claim（`live_usage_day_words.py`）：新句子印的两个日期各自回到发它的字段
  （`etf_book.next_decision_face.calendar_last` / `...projection.date`）。

## 3. 读数

| 项 | 值 |
|---|---|
| 锚点 `last_decision_bar` | 2026-12-09（相位 0，20 根网格） |
| 票面 as_of bar | 2026-12-10 |
| 到下一根网格还需要 | **19 个交易日** |
| 官方日历还覆盖 | 15 个（12-10 → 12-31） |
| 还差 | **4 个交易日**（落在官方日历之外） |
| 推算最早日期 | **2027-01-07**（已扣 2027-01-01 元旦休市） |
| 再多一个未公布休市 | 2027-01-08 |

## 4. 验证（全部实跑）

| 腿 | 结果 |
|---|---|
| `etf_book_next_decision.py selftest` | **29/29 PASS**（新增 L24 相位算术精确、L25 推算不进官方答案、L26 推算日是工作日且晚于日历尾、L27 多一个休市只后会移、L28 能答的日历不出推算、L29 页面/句子里「读不出来」与「推算」并存） |
| `etf_book_next_decision.py check` | `CHECK_OK verdict=UNKNOWN next=None claims=3 off_grid=0`（check 新增：已发布面的 `projection.date/needed/missing` 与重推不一致即红） |
| `ceo_live_usage.py --selftest` | ALL PASS |
| `ceo_live_usage.py check` | `OK — the page is at least as new as all 56 face(s) it quotes` |
| `live_usage_day_words.py check` | **189 处日期 / 155 条规则 / 0 处判不了 / 0 处无规则可核**（新增 1 条规则认领两个日期） |
| `zh_page_prose_census.py` | `new=0`（中文页无新增英文散文） |
| 链腿 `--only=next_decision,ceo_live_usage,live_usage_day_words,etf_book_order,etf_book_order_card` | 5/5 rc=0（`etf_book_order` 46.7s 重生成票面把 `projection` 带进内嵌面） |
| 守卫 | attrition **CLEAN**（4 账本，2 处历史缩行 healed）／pool_dualrun **ZERO-DRIFT**（751 条，streak 51）／compute_audit rc0 `FLAG:pool_starvation,supply_floor`（结构/日历缺口，非本机缺活）／py_watermark `insufficient_history`（open 票 0 / pool 0，板清） |

## 5. 自捕（第一版就是错的，记下来防再踩）

1. **链腿名 ≠ 脚本名**：`--only=etf_book_next_decision` 直接 rc=2 `unknown leg(s)`，真腿名是 `next_decision`。
   脚本名带 `etf_book_` 前缀、腿名不带——按脚本人肉拼腿名会白跑一轮。
2. **官方日历刷了也没变长**：本轮先跑了一次 `exchange_calendar_audit.py run`（sina 一发、union 写、只增不减），
   覆盖尾仍是 2026-12-31 —— 所以「查不到 2027」不是我们没刷新，是源只发已公布年份。这条结论写进了 why/sentence。
3. **不是「签名对不上」**：原句把一个日历覆盖问题说成三个面对不上。修的时候顺手把理由改对了——
   否则读者会去查三个面，而三个面本来就是一致的。

## 6. 诚实边界（不宣称的）

- 推算日期**不是官方交易日**：它按周一到周五排，只有已公布的固定休市被扣掉；官方日历公布 2027 年后以官方为准，
  且推算只会后移。页面与 face 都把这句话印在手边。
- 官方 `next_bar` 仍是 `None`、verdict 仍是 `UNKNOWN`：本轮没有把推算升格成答案，只把「还差几根、最早哪天」印出来。
- 全量 500+ 腿 S6 链本轮未跑（只跑点名 5 腿）；冒烟沿用 2026-12-11T06:10:06 的 918/918，未重跑。
- 计划任务腿按 CEO 2026-10-17 本地自动化清理令保持停用、未新建。
