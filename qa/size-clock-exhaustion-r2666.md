# r2666 · 日历跑完的那天，尺子面不该给一张已花掉的会期签字；整数手削减要把未投出的现金算进目标

日期：2026-12-09 · 机器：bm-c · 轮号：2666

## 1. 缺陷出生站（两枚，同一条链上相隔两步）

| 站 | 缺陷 | 后果（本轮实测） |
|---|---|---|
| `scripts/etf_book_size_rulers_decision.py::decision_date()` | 时钟答「排不出下一根」时直接落到字面量 `DECISION_DATE_FALLBACK = "2026-11-11"`，而这个日期比它服务的生产表还旧 19 个会期 | 12-09 的生产表被签成 11-11，权限回执跟着变成「11-11 那场必须把 k 压到 0.402137」，而今天的票在 0.431646 → 决策线读到两张永远不会一致的收据：`DECISION_DATE_DISAGREES 2026-11-11 vs 2026-12-09`、`PERMITTED_K_DISAGREES 0.402137 vs 0.431646`，整条决策线红，报不出任何尺寸 |
| `scripts/etf_book_cut_order_gap.py::trim_legs()` | 目标权重按 `permitted / n_hold` 摊到腿上，而 `k_after` 的定义是「腿 + 未投出的现金（`und` 折算）」，两者差 `und/100` | 实测 permitted 0.402137、腿削到 0.401810、`k_after=0.402277` → 比权限高 **0.00014（140 元）**，决策线印 `TRIM_DOES_NOT_REACH_PERMISSION 0.402277 > 0.402137`，一条「每条规则都守了」的削减被判成不守 |

## 2. 触发条件（为什么今天两个一起露头）

- `data/exchange_calendar.csv` 止于 2026-12-31；12-09 是相位 0 的决策日，从它起只剩 16 个交易日 < 20 → `next_decision` 诚实答 `bar=None`（r2665 刚把这条诚实答案接通）。
- 于是 `decision_date()` 走进 fallback 分支 —— 这一支一直存在，但此前时钟总能答出下一根，字面量从没被真正用上。**日历跑完的第一天就是它暴露的一天。**
- 第二枚只在「腿的取整余量 < 未投出现金」时露头：五条腿各自 floor 最多留下约 0.0029 的余量，`und/100 = 0.000457` 通常被这点余量盖住；本轮权限下移、取整余量只剩 0.0003 左右，差额第一次露出来。

## 3. 修法（两处，各自最小改动）

1. `decision_date()`：时钟排不出下一根时，先看生产表自己的 `last_decision_bar`（表自己刚在哪个会期落过决策），有就用它并标 `source="sheet_last_decision_bar"`、why 里写清「时钟排不出更远的相位日，本表签的是表自己落决策的那一场（DATE）」；两者都缺才回落字面量，并置 `stale=True` 明示「这是打字打进去的旧日期，比表还旧」。
2. `trim_legs()`：`room = permitted - und/100`，目标权重按 `max(room, 0)/n_hold` 摊 —— 与 `k_after` 的定义落在同一个算术里（r2465 族）。

自检各加一条负控：
- L12b：时钟穷尽 + 表带 `last_decision_bar` → 必须签那一场，且签名日期不得早于表（合成腿会同时挡住「落回到旧字面量」）。
- L5b：一条腿单价 100、permitted 0.5、`und=0.5` 的夹具 —— 旧算法落在 0.505（超 0.005），新算法落在 0.495。

## 4. 实跑证据

| 证据 | 结果 |
|---|---|
| `python scripts\etf_book_size_rulers_decision.py --selftest` | **26/26 PASS**（新增 3 腿） |
| `... size_rulers_decision.py run` | `decision_date=2026-12-09` · `source=sheet_last_decision_bar` · `identity_broken=[]` |
| `... etf_book_rebalance_permission.py run` | `permitted_k=0.402137` · `k_now=0.431646` · `cut_cny=29509` · **`decision_date=2026-12-09`** |
| `... etf_book_cut_gate_pass.py run` / `--check` | **15/15 PASS**（前一发 14/15，唯一红是「cap 已在上游生效而自检仍假设它未生效」——重算权限日之后该假设恢复成立） |
| `... etf_book_cut_order_gap.py --selftest` | **30/30 PASS**（新增 L5b） |
| `... etf_book_cut_order_gap.py run` / `check` | `k_after=0.401635 ≤ 0.402137` · `trim_within_permission=true` · `sold=30011.1` · `lots=233` · **check 9/9 OK** |
| `... etf_book_order.py run` | rc=0，票面重写（含新削减表），`size band WITHIN_BAND` |
| `... etf_book_decision_line.py run` / `check` | **rc=0 / CHECK_OK**，判词 `SIZE_AT_THE_PERMISSION_THE_GATE_DOES_NOT_MOVE`：卖 233 手（30,011 元）落到 k=0.401635，单边成本 24.01 元 + 年化 280.34 元 carry，换掉 3,245.99 元/年的预期收益 |
| `python Tools\probe_book_page_inputs.py check` | OK（65 个输入面全部不旧） |
| `python scripts\etf_book_ceo_page.py run` | 书页重画：5 名 · book 401,811 · cash 598,189 |

## 5. 诚实边界

1. `decision_date` 的新来源是「表自己的 `last_decision_bar`」——这在日历跑完时是**唯一能自证的会期**，但它不等于「下一场决策在哪天」；字段 `decision_date_source` 已改成 `sheet_last_decision_bar` 以便下游区分，`rolling`（旧滚动读法）保持原样披露。
2. `cut_gate_pass` 的 15/15 是在权限日回到 12-09 之后成立的；如果以后有人把权限日改回未来，那条「cap 尚未生效」的自检腿会重新成立，属设计内行为，但**本轮没有把它改写成两态分支**，如实记录。
3. 削减表 5 条腿的逐行价格仍是票面里的 11-06 选名单（`basis` 字面写着「illustrative」），本轮只保证**袖套总额精确**；逐腿金额不是当日可下单价。
4. 决策线判词里的「foregone return 3,245.99 元/年」来自票面的实现 CAGR 与 repo 利率之差，是**同口径估算**，不是回测重算。
5. 书页 `PAGE_MIXES_BARS`：75 个带日期的节里 45 节不在 12-09（最旧停在 11-11 `width_fit`，落后 20 个交易日），6 节无日期 —— 这是既有披露债，本轮未处理。
6. 冒烟未整链复核：本轮只按红项逐条跑，889 腿全量冒烟未起（上一张 19:10 的转录是 r2665 时代读数，不能当本轮证据）。

## 6. 记账

轮报告 1 处 + state 1 处 + 心跳 1 处 = **3 处**（≤5 预算内）。
