# QA · r2733 · CEO 一页纸的「怎么下单」执行注记 + 容量面双百分号修复

> 轮次：bm-c round 2733（2026-12-11 03:0x）
> 面：`scripts/ceo_live_usage.py`（新增 §⑥ 执行注记）、`scripts/live_usage_day_words.py`（两条 claim 规则）、
> `scripts/etf_book_rebal_capacity.py`（`%%` 字面量修复）、`docs/live_usage/LIVE-2026-12-11.{md,json}`（重出）

## 1. 这一轮回答了什么

r2731 量出「同一笔 2,000 万，一次性下单 20.10bp / 成交 84.4%，摊 3 天 13.48bp / 成交 99.4%」，
r2732 又把等待项拆成大盘 beta 与残差、并指出 3 天与 5 天的差小于一个标准误。
这些读数此前只在 `results/` 里，CEO 的一页纸（⑥ ETF 复合书）从头到尾只说「今天做什么」，
不说「这张单怎么下手」。本轮把它写进页面，**照抄面的数**，不重算、不下判词。

页面上新增的三行（原文）：

```
- **要真把一笔大钱装进去，怎么下单**（盘口 2026-12-10 · 同一笔 ¥20,000,000）：一次性下单付 **20.10bp**、只成交 **84.4%**；摊 **3 天** 付 **13.48bp**、成交 **99.4%**；摊 5 天 13.44bp、8 天 15.29bp；摊到 20 天又回到 **26.34bp**（冲击项降到 9.72bp，等待项 +21.53bp 把它吃回去）。
    - 这张曲线能站住的只有一句：**别一次性买完**——总价在 3 天见底（添 5 天只差 0.04bp），再往后等不再省、越等越贵。这是读数不是判决，它不带「明天该买几天」的建议。
    - 出处：`results/etf_book_fill_window_beta.json`（盘口 2026-12-10）+ `results/etf_book_fill_window_price.json`。
```

## 2. 闸门（逐项实测）

| # | 检查 | 命令 | 结果 |
|---|------|------|------|
| 1 | 容量面的双百分号消失 | `python -c "...honest[2]..."` | `'%%' in json.dumps(...)` = **False**；文本为 `at the 5% cap` |
| 2 | 文本审计不再把该文件判红 | `python scripts/reader_text_audit.py` | **PASS**（16694 files / 1131 hits，rc0；此前 rc1 = `OFFENDER results/etf_book_rebal_capacity.json /honest[2] doubled-percent`） |
| 3 | 页面重出 | `python scripts/ceo_live_usage.py` | rc0，写出 `LIVE-2026-12-11.{md,json}` + `LIVE-latest`（state=RED · cap=20% · 6 members） |
| 4 | 新句子带上日期归属 | `python scripts/live_usage_day_words.py` | **PRINTED_DATES_AGREE**：170 处日期 / 145 条规则 / **0 处无规则** / 0 处对不上（此前 168 处 / 143 条） |
| 5 | 页面自检未被打破 | `python scripts/ceo_live_usage.py --selftest` | **492/494 PASS**；两条红=`r2218` 停止规则两腿（见 §3，HEAD 版本同样红，不是本轮引入） |
| 6 | 容量面数值复现 | `python scripts/etf_book_rebal_capacity.py run` | 20M 9.0284 / 50M 6.2876，与 r2727 发布值逐位一致（`9.03` / `6.29`），verdict `CAPACITY_KILLS_THE_LEVER` 不变 |

## 3. 如实披露：两条**不是本轮引入**的红

`ceo_live_usage --selftest` 的两条 r2218 腿（「页面说了这张票会不会被自己的规矩喊停」/「被判停时必须印停手」）
在**本轮之前的 HEAD 版本上同样失败**——用 `git show HEAD:scripts/ceo_live_usage.py` 跑同一套自检复现：

```
[FAIL] the page says whether the ticket gets stopped by its own rule (r2218)
[FAIL] a breached gate says stop on the page and never prints 不提示 (r2218)
```

根因是数据面不是代码：`results/etf_premium/PREMIUM-2026-12-10.json` 里的 `ticket` 是
`TICKET-2026-12-09.json`（执行闸面比这一页的票面**早一代**）。页面按 E685 正确地拒绝引用它，
于是「会不会被自己的规矩喊停」这一句在页面上是拒绝句而不是判词；自检要的那个判词因此找不到。
修法在上游（闸面要按 12-10 的票重出），不在页面；本轮不擅自放宽判据，也不把拒绝句当成过闸。

## 4. 未验证（如实）

1. 执行注记是**引用**，不是对今日票面的建议：面量的是 2,000 万、5 名等权、5% ADV 口径，与今天 40 万级的票面不同规模（页面里已分两处印）。
2. 3 天 vs 5 天的 0.04bp 差不等于「3 天最优」——r2732 已量出该差小于一个标准误，页面照此措辞。
3. `live_book_day_words` 仍有 1 处历史 offender（`width_fit` 定价在 2026-12-09、句子里用「今天」）：
   出生地是该面自己的重出，不在本轮射程；本轮把它的判词从 rc1 缺陷降为 STALE（页面已是 12-11，面停在 12-10）。
4. S6 链本轮未重跑（链刚跑完 538 腿 / 17 红，单驱动者律），冒烟 916 腿 897 过 / 19 红按律采信。
