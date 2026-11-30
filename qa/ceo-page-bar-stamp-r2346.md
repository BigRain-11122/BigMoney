# r2346 · CEO 一页纸：句子里说的「今天」= 哪一根 bar

轮次 r2346 · 机器 bm-c · 2026-12-01T03:00–03:14+08:00

## 问题（上一轮留下的红）

`live_usage_day_words` 腿判 **PRINTED_BUT_UNANCHORED**：
一页纸上 27 行日词里 **11 行读不出是哪一天**，另 **20 处日期没有规则可核**。

两类缺陷，性质不同：

1. **真缺陷（8 行）**：页面是 **2026-12-01** 的，bar 停在 **2026-11-30**。§⑩b 与 §⑪ 有 8 句话把 11-30 的量说成「今天」——
   读者在 12-01 早上读到「今天能下单 0 条」，读到的是 11-30 那本账。这正是 r1849/E685 那一族：
   **句子必须带它自己那根 bar，而不是裸写「今天」**。
2. **规则缺口（3 行）**：`溢价面零行`／`执行闸面未产出`／`溢价面今天读不到`——这三句明说**今天不印数**，
   是诚实的「无面形态」，却因为没有对应规则被算成债。

## 改法

**生产面 `scripts/ceo_live_usage.py`（只改措辞，不改数）**

| 位置 | 旧 | 新 |
|---|---|---|
| §⑩b | `**今天两边的读数**` | `**两边的读数**` |
| §⑩b | `今天的袖读数离最近的档位线` / `所以今天的档位`（×2 处） | 去掉「今天」（本节自带出处 cutoff） |
| §⑪ 标题 + 目录 | `⑪ 今天哪条结论能下单、卡在哪` | `⑪ 哪条结论能下单、卡在哪` |
| §⑪ | `今天能下单 N 条` | `能下单 N 条` |
| §⑪ 分组 | `**今天卡在「X」的 N 张**` / `**今天这一关都过了的**` | 去掉「今天」 |
| §⑪ 引原句 | 直接引用答案簿 `…今天卡在：资本线 IC…` | `_cond.replace('今天卡在：','卡在：')`（引文里那个「今天」不是本页的日子） |

**审计面 `scripts/live_usage_day_words.py`**

- 新增诚实形态 `—今天不印数`（语义护栏：必须同时点名「未产出/读不到/零行/缺面/不冒充」，
  且行内不得出现 `x.xx%`；只印读数再说「今天不印数」仍算债）。
- 新增 **9 条映射规则 + 1 条桶分类**，把剩余 20 处日期接到页面自己 JSON 上已有的字段：
  `freshness.monthly[0].cutoff` / `market.clock_asof` / `risk_tape.cutoff` /
  `risk_tape.kill_day_unavailable.*` / `risk_tape.panels.*` / `freshness.expected_bar` /
  `pair_rebalance.*` / `cb_sleeve_today.*` / `sleeve_ruler_second_opinion.*` /
  `wallet_ride.*` / `answer_book.cutoff|generated`。
- 判词点名（r2226）：`PRINTED_BUT_UNANCHORED` 不再只说「N 行」，
  而是逐条点名「标题」+ 该行前 46 字（超出 5 行时注明还有几行）。
- 自检 35/35（新增 5 腿：诚实形态计数、矛盾的「数+今天不印数」必须算债、
  判词必须点名、映射必须读字段——把 `pair_rebalance.bar_last` 改成另一天必须判 mismatch）。

## 证据

```
$ python scripts/live_usage_day_words.py check
verdict PRINTED_DATES_AGREE | page 2026-12-01 | bar 2026-11-30 | printed 19 lines (self-dated 12 / undated 0)
  DATES claims 166 | ok 166 | mismatch 0 | unverifiable 0 | unmapped 0 | rules 122
  DAYS  claims 0 | stale 0 | honest-forms 7
  DATE-BUCKETS identifier=3, quoted_producer_sentence=10, receipt_ledger=1
```

- 链腿：`python Tools/s6_chain_bmc.py --only=live_usage_day_words` → **1/1 rc0（0.1s）**（check-only，无重写）。
- 生产面自检 `python scripts/ceo_live_usage.py --selftest`：**与 HEAD 基线逐项相同**——
  6 条 `swap/premium` 面红在 HEAD 版上一样红（已用 `git show HEAD:` 版本 A/B 实测），本轮改动 **0 新增红**。
- 冒烟判据直跑：`ceo_page_answer_book_problems()` → `[]`；`ceo_page_wallet_ride_problems()` → `[]`。

## 诚实披露（未做 / 没解决）

- 同一族的另两条腿 **本轮未动**：`live_book_day_words` / `daily_report_day_words`（另两张纸的裸「今天」，下一轮）。
- 全量冒烟 **未跑**（~950s），红数不声称下降。
- 6 条 `swap/premium` 面红是**环境态**（面缺/票面不符），本轮未修。
