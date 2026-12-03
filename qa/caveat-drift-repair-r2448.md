# QA · 决策面 caveat 自体漂移根治（r2448 · bm-c）

**对象**：`scripts/capital_marginal_road.py` + `results/capital_marginal_road.json` + `research/CAPITAL_MARGINAL_ROAD.md`
**配套**：`scripts/capacity_caveat_drift_audit.py` + `results/capacity_caveat_drift_audit.json`
**日期**：2026-12-04 · 证据截止 2026-12-02

## 缺陷（谁发现的、为什么要修）

r2425 已用原始面板独立复算判定 `CAVEAT_IS_STALE_THE_BODY_IS_RIGHT`，但当时按多宿主静默律只出审计件、未改生成器；于是每轮 S6 再生都把陈旧句子重新印一遍（今晨 07:23 再生件仍是旧句）。本轮回填该欠账。

四处**同根**（人写字串 vs 活事实）：

| 位置 | 旧印 | 活值 |
|---|---|---|
| caveat[0] 年化 | 11.11% | 11.48% |
| caveat[0] 容量计数 | holds on 4 of the last 60 sessions | fits on 60 of 60 |
| caveat[2] 盘口读数 | 6.361pp | 6.451pp |
| caveat[4] 台阶 | 129,566 CNY | 184,078 CNY |

第二处是判词的承重句（"the marginal yuan is priced at a rate the book cannot currently execute"）——与同页 verdict 词 `…_BUT_THE_RICHER_BOOK_HAS_ROOM` 相反；第三处是**符号**被读成文字：`over_line_after_step_cny = -3,451,432.29` 被印成 "already -3,451,432 CNY **past** its own capacity line on 60 of 60 sessions"（负号=在闸内，且计数是"通过"数）。

## 修法（派生，不重写判据）

1. 新增 `capacity_side(cap)`：**由符号选词**（`past` / `below`），并同时产出表格单元与判词子句——两处不再各写各的。
2. 新增 `capacity_caveat(facts, cap)`：caveat[0] 从活面取年化、计数器、当日 ADV 读数、窗口最差值。
3. caveat[1]/[2]/[4] 改 `%` 派生（名义额/两条 carry 读数/台阶），不再手写数字。
4. 判据、线（1.0%）、裁定分支一律未动：只改"怎么说"，不改"怎么判"。

## 验收记录

| 项 | 判据 | 结果 |
|---|---|---|
| 自检 | `capital_marginal_road.py --selftest` | **22/22**（新增 7 腿：活年化/无陈旧年化/符号两侧各一腿/caveat 三处派生） |
| 面一致 | `capital_marginal_road.py --check` | **CHECK OK** verdict=`THE_STEP_IS_PRICED_WORSE_BUT_THE_RICHER_BOOK_HAS_ROOM` |
| 页一致 | 页块 == `render_page(face)`（check 内建） | 通过（改一字即 rc3） |
| 审计面 | `capacity_caveat_drift_audit.py run` | **`CAVEAT_AGREES_WITH_BODY_AND_RECOMPUTE`**，A 100.0% / B 100.0% / face 60-of-60 |
| 审计自检 | `capacity_caveat_drift_audit.py selftest` | **PASS**（2 checks；旧措辞正控 `4 of the last 60` 仍可解析=他机陈旧面照样定罪；新措辞正控 `60 of 60` 可解析） |
| 载运 | 链腿 `capital_marginal_road`（check 先于 run） | 面在位、check 绿 → 下一轮链跑即再验 |

## 判定与它改了什么

- 判词不是"更赚钱/更不赚钱"，而是**同一个 1,184,078 CNY 上三条路的边际读数**；本轮修正的是它对读者的结论：旧句说"这本书在 60/60 个交易日都越了自己的容量线，所以只能去找第三条路"——假的。活面：1% ADV 线在 4,635,510.54，台阶后仍有 **3,451,432.29 CNY 余量**、60/60 交易日装得下。**卡住下一笔钱的是台阶的价格（整手不可分割），不是书的容量**。
- 未改的诚实面：这一面仍不定价"某天该名册自身 ADV 塌陷到把同一张票顶出 1%"的情形（已写进 caveat[0]）。

## 未做（如实）

- `capacity_caveat_drift_audit` **尚无链腿**（r1282 孤儿面族）：本轮链片在飞（pid 77088，111/457），改 `Tools/s6_chain_bmc.py` 的 LEGS 会让在飞进度的腿序号错位（status 已报 456 vs 457 的差异），故顺延到链收口后单独一轮接线。
- 同一形态的"文字里手写数字"未全族普查：本轮只治这条 CEO 面，其余面若同病需按 r1282 逐面抓。
