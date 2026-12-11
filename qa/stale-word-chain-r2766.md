# QA — r2766 链上「说了 STALE 却不付款」四处 + CEO 页成交窗口面复活 + 页面腿挪到最后

- 轮号：2766（bm-c）｜日期：2026-12-11 19:0x-19:4x｜面：`docs/live_usage/LIVE-2026-12-11.md`
- 脚本：`Tools/s6_chain_bmc.py`、`scripts/etf_book_today_capacity.py`、`scripts/etf_book_thin_day_census.py`、
  `scripts/etf_book_live5_capacity_quantiles.py`、`scripts/etf_book_do_or_wait.py`、
  `scripts/etf_book_fill_window_price.py`、`scripts/etf_book_fill_window_beta.py`、`scripts/live_usage_day_words.py`
- 判据来源：r2765 轮报告「下个里程碑」前的自然推进（今日 12-11 bar 落盘后，CEO 页最旧的一面仍停在 12-10）

## 修的是什么（一句话）

今天这根 12-11 bar 落进面板后，CEO 页有三行「成交窗口 / 今天做还是分开几天做 / 这单装得进市场吗」
落回「今天不印这个数」；根因不是那几面没算，是**链从来不会付它们的刷新费**——
四个探针都印了 STALE（或等价语义），却没有一个用链认的那个词+退出码，
另有一对面（成交窗口价格/分解）**根本不在链上**。而页面自己又排在它三个输入之前 300 行，
所以即使跑了全链，页面也会比输入旧一根 bar。

## 四处病 + 一处链序（全部实弹）

| # | 面 | 病 | 修 |
|---|---|---|---|
| 1 | `etf_book_today_capacity` / `etf_book_thin_day_census` | `check` 印 `STALE:` 却 `return 0` —— `s6_chain_bmc.run_leg` 只在非零退出时才付声明的 refresh，于是面停在 12-09、两轮链都没治 | 改 `return 2`，并在输出里写明「the chain pays the refresh on this word」（r1850 契约） |
| 2 | `etf_book_live5_capacity_quantiles` | ①先花 45s 重建再判，②印的是 `cutoff moved`（不是链的词），③join 把 12-11 的新 picks 与 12-10 的年闸比 | 加两个 0.01s 的钟（面板 bar / 年闸 live_picks_asof），任一不等=STALE rc2，之后才做深比较 |
| 3 | `etf_book_do_or_wait` | `check` 只看它消费的两张 receipt，不看面板 bar —— 页面因此把「时点」块降级成不印数 | 加面板 bar 钟（STALE rc2）；receipt 比较照旧 |
| 4 | `etf_book_fill_window_price` / `_beta` | **没有链腿**（r1471 形：能 run 的发布面没有写手在链上）——票面一前进，页面就按 E685 拒印「怎么下单」 | 互为钟：价格面/分解面都以**票面的 `as_of`** 为 cutoff，落后即 STALE rc2；两条腿登记进链（票面之后） |
| 5 | `Tools/s6_chain_bmc.py` | 页面腿在 2522 行，而 `punctuality_write`(3089) / `late_sheet_price`(3114) / `do_or_wait`(3129) 都在它后面 —— 全链跑完页面仍比输入旧一根 bar | 把 `ceo_live_usage` + `live_usage_day_words` 挪到 LEGS 末尾（页面是最后消费者），553 腿无重复、selftest 20/20 |
| 6 | `scripts/live_usage_day_words.py` | 泛式规则 `容量面量的是…` 命中「同规模容量面量的是…」内部，同一对日期被两个面各认领一次；两面对面同日时看不出来，今天 split 才炸 | 加 `(?<!同规模)` 负向后顾；另补 5 位置容量面的两日期规则与「另一个盘口…今天不印这个数」诚实型 |

## 今天页面拿回了什么（12-11 同日同尺）

- **怎么下单**（盘口 2026-12-11 · 同一笔 ¥20,000,000）：一次性 **20.10bp / 成交 84.4%**；
  摊 3 天 **13.38bp / 99.4%**；摊 5 天 13.34bp；摊 20 天回到 **26.29bp**（冲击降到 9.67bp，等待项 +21.54bp 吃掉）。
- **今天做还是分开几天做**（12-11）：等 1 根 bar 贵 **¥1,830**、3 根 **¥2,812**、5 根 **¥4,027**；
  三档 t=-4.64/-4.19/-4.33；单张纸仍是抛硬币（晚一天更好 40.5%，中位 -¥1,159）。
- **这单装得进市场吗**（1% ADV·盘口 12-11）：今天读数 **0.8766%**，能过的资本上限 **¥1,140,830**；
  用本单自己的名字重量 **0.1626%**（过线，可放大 **6.15×** 到 ¥2,472,404）。
- **5 个位置能吸收多少钱**（12-11）：票面 **¥5,704,149**（中位日）· 69.0% 决策日做得到 ·
  九成日子 ¥4,372,922 · 近 250 决策日最低 ¥3,705,784；今天这笔 ¥401,919 = 9.2% / 10.8%。

## 证据（全部实跑）

1. `python scripts/etf_book_today_capacity.py selftest` → **16/16**；`..._thin_day_census.py selftest` → **18/18**
2. `python scripts/etf_book_fill_window_price.py --selftest` → **19/19**；`_beta --selftest` → **21/21**
3. `python scripts/etf_book_do_or_wait.py selftest` → **20/20**；`python scripts/live_usage_day_words.py --selftest` → **44/44**
4. `python Tools/s6_chain_bmc.py --selftest` → **20/20**；LEGS=553，无重名
5. 链实弹（同一轮记录）：`today_capacity` STALE→refresh→**CHECK OK**；`thin_day_census` STALE→refresh→**CHECK OK (MATCH)**；
   `fill_window_price/beta` **CHECK OK @2026-12-11**；`year_gate_write` **27/27 PASS**；`wrapper_year_gate` **15/15**；
   `live5_capacity_quantiles` **check OK @12-11**；`capacity_edge` refresh→ok；`late_sheet_price` **10/10**；
   `do_or_wait` **13/13**；`etf_book_2026_recurrence` PASS；`chain_writer_audit_check` 7 faces / 0 newly paired；
   `chain_contract_word_audit` ok（n_current 29）
6. `python scripts/ceo_live_usage.py --selftest` → **ALL PASS**；`check` → OK（页 ≥ 所引 50 面）
7. `python scripts/live_usage_day_words.py check` → **187 处日期 / 156 条规则 / 0 判不了 / 0 无规则可核**，rc0
8. `zh_page_prose_census` → `hits=6 inherited=6 new=0` rc0
9. `attrition_ledger_guard scan` → **CLEAN**（4 账本、若干历史缩行 healed）；
   `pool_dualrun_reconcile` → **ZERO-DRIFT**（751 条，streak 51）
10. `compute_audit` rc0 `FLAG:pool_starvation,supply_floor`（日历/结构缺口，非本机缺活）；
    `py_watermark probe` rc0 `insufficient_history`（open 票 0 / pool 0，板清）

## 诚实边界（未做）

- 553 腿全链本轮未跑（10 分钟窗），只跑点名批与链尾验证批；全链下一次自然轮覆盖。
- 冒烟沿用 06:10 那张 **918/918**；本轮改的六个脚本各自单跑了 selftest，未逐条登记进 918 套。
  其中两个容量面的冒烟腿（smoke_test.py:18415/18422）读的是 `check`，现在面已绿，腿也为绿。
- `data/` 的 12-11 波（1741 件 +1745/−6）按 r2721 先例单独落一次；`Money02/data/lhb/*.parquet` 属 LHB 车道，本轮不吞。
- 页面上仍有一行诚实降级：`这一腿要不要换成更便宜的：溢价面今天读不到…今天不印数`（溢价面自身状态，非本轮引入）。
- `card lot recount mismatches: 3` 既有提示仍在（非本轮引入，未修，如实记）。
