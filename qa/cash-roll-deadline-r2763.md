# QA · 「今天这笔闲钱滚哪一档」为什么永远答不出来（r2763，2026-12-11）

**这一轮修的是什么**：CEO 页 ⑥ 里有一行在问「¥598,306 的闲钱今天滚哪一档」，它印的却是
**读不到指令（no tenor has a quote on 2026-12-10 that matures on or before 2026-12-09）**——一句
永远成立的话。根因不是没有报价：`etf_book_cash_roll_today` 把「现金要回来的期限」读成了
`etf_book_cut_order_gap.decision_date`，那是**这张票被决策的那根 bar（2026-12-09）**；而利率面
自己的最后一根 bar 已经是 **2026-12-10**。一笔 12-10 报出的合约最早也要 12-11 到期，永远不
可能「在 12-09 之前到期」→ 每一档都被排除，这一行从利率面推进那天起就不可能再给出答案。

## 判据与证据

| 判据 | 证据 | 结果 |
|---|---|---|
| 缺陷是结构性的，不是缺数据 | 修复前：`verdict=NO_INSTRUCTION`、`reason=no tenor has a quote on 2026-12-10 that matures on or before 2026-12-09`；同一面 `cash_cny=598306.0`（= nav 1,000,000 − ordered 401,694）、`as_of=2026-12-10`、`decision_date=2026-12-09` | 复现 |
| 期限语义改对 | 期限=**下一根决策 bar**。当票面的决策 bar 已在报价 bar 之后/同日：那个日期不约束任何事（钱不欠给过去的一天），而下一次决策的日历日不可印（页面自己的下次决策面读 UNKNOWN），所以只承诺**隔夜**。面新印 `deadline={binds,date,book_decided_at,reason}` | PASS |
| 旧规则不被推翻 | 决策 bar ahead 时仍按「maturity ≤ 决策日」筛（selftest 腿：`out["deadline"]["binds"] is True` 且 date=2026-12-09） | PASS |
| 面真的答了 | `python scripts/etf_book_cash_roll_today.py` rc0 → **ROLL_GC001_TODAY**：报价 1.305%、扣费净 **0.94%/年**、2026-12-11 到期；¥598,306 = 沪市 **500,000**（10 万起）+ 深市 **98,000**（1 千起），**剩 306 放不进去**；相对天天滚 GC001 多赚 **−9.80 元/年**（诚实：这一档不买任何额外收益，它只是把闲钱放上线） | PASS |
| 自检含新腿且真跑 | `--selftest` → **25/25**，其中 r2763 三腿：过去期限仍出隔夜指令／deadline 印来源且 binds=False／决策在前时旧规则照旧 | PASS |
| 面自身一致 | `--check` → `{"ok": true, "problems": [], "moved_inputs": []}` rc0 | PASS |
| 页面读的是同一趟 | CEO 页重生成 rc0；⑥ 新句：**GC001（1 天）… 净 0.94%/年，2026-12-11 到期；期限取下一根 bar（2026-12-11）：票面上的上次决策 bar 2026-12-09 已经在报价 bar 之后，下一次决策的日历日不印，所以只承诺隔夜** | PASS |
| 页面日词仍全部可核 | `live_usage_day_words check` → **187 claims / ok 187 / mismatch 0 / unmapped 0 / rules 154**；自检 **44/44**（新增两条 claim 规则把三个日期钉到 `cash_roll.matures` / `cash_roll.deadline.date` / `cash_roll.deadline.book_decided_at`） | PASS |
| 页面自检全绿 | `python scripts/ceo_live_usage.py --selftest` → **ALL PASS** | PASS |
| 中文页禁新增英文散文 | `python scripts/zh_page_prose_census.py` → `hits=6 inherited=6 new=0` rc0 | PASS |
| 链腿真跑 | `python Tools/s6_chain_bmc.py --only=cash_roll_today` → **0.9s rc0**；`--only=ceo_live_usage,live_usage_day_words` → 两腿 rc0；链自检 **20/20** | PASS |
| 守卫腿 | attrition `CLEAN`（4 账本，1 处历史缩行 healed）；pool_dualrun `ZERO-DRIFT`（751 条，streak 51） | PASS |

## 两把尺子（照实印，别互相代入）

- **毛报价 1.305%/年**（`data/repo_daily/GC001.csv` 2026-12-10 收盘）；
- **净 0.94%/年**＝毛报价 − 手续费年化 0.365pp（0.1bp/合约 / 1 天 × 365）；
- 页面上另一行「按最近一笔并扣 25bp 保守折扣约 ¥6,354/年」是**毛口径的保守折算**，不是净额；
  两行都印，读者别把 ¥6,354 当成这一档能拿到的钱。

## 未做（如实记）

1. 全量 S6 链（500+ 腿）本轮未跑，只跑点名三腿；`compute_audit` / `py_watermark` 本轮未跑。
2. 全量冒烟沿用 2026-12-11T06:10:06 的 918/918（r2412 采信律）；本面与页面本轮各自单跑过。
3. 期限仍以「下一根 bar」表达，**下一次决策的日历日依旧不印**——那是 `etf_book_next_decision` 的面债，
   本轮不去猜它；等那张面对上签名，这一行会自动换成日历日。
4. 没有改利率面板、没有新增试验、账本 +0。
