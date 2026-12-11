# QA — 拆单指令接进 CEO 一页纸（r2771 bm-c）

正身：`scripts/ceo_live_usage.py::_etf_split_fill_face` + ⑥ 节渲染块（排在「怎么下单」之后）
产物：`docs/live_usage/LIVE-2026-12-11.md`（⑥ 节新增一行 + 两行小字）
性质：**接力轮**——r2770 的下一站指针写的就是这一句：「把拆单指令以 2.47M / 1% 线自己的资本档接进 CEO 一页纸，不与 20M / 5% 那档混算」。面自己（`results/etf_book_split_fill.json`）的答案块也点名了这一页（`answers.c_live_page`）。此前 CEO 页只有 2,000 万 / 5% 那条曲线。

## CEO 页现在新增的是什么（原文，2026-12-11 页面）

```
- **这单要拆几天卖**（¥2,471,448 · 5 名 · 闸线 1.0% ADV，与上面那条 ¥20,000,000 的曲线不是同一个资本档）：
  **2 个交易日等权、每天只占 1% ADV**；年化 **10.06%**，当日一次买完是 10.35%——一年少 **0.29pp**；
  最薄的一条腿要 **5 天**，728 条腿里 7 条超过 3 天（0.96%）
  - 面自己的判词：**WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS**——钱上几乎不疼，疼在尾巴（总量小的那些名字要更长的天数）；
    按这一档下单就是「分 2 天等权买、每天不超过 1.0% ADV」，同一天一次买完那档才是发布曲线用的口径。
  - 出处：`results/etf_book_split_fill.json`（口径 2026-12-11·两个资本档的数不能互相借）
```

## 三条不变量（自检钉死）

- **两个资本档不串**：2,471,448（1% 线）与 20,000,000（5% 线）在同一页上分行印，句子里明写「不是同一个资本档」；自检断言两个金额不相等且都在场（`the split-fill tier is named apart from the fill-window tier`）。r2770 的票面（2.47M 那本）与 CEO 页（20M 那本）各自只说自己那本。
- **不重算**：`_etf_split_fill_face` 只读面，读的是面自己发布的 arm（`same_day_uncapped` / `split_2d_at_cap`）与 `leg_days`；页内没有任何拆单算术，不拥有第二套实现。
- **缺面/跨 bar 不造数**：面缺失 → 「拆单面未产出（缺面不读 0）」；面 cutoff 与票面 bar 不同日 → 「今天不印这个数」。两条各有自检腿。

## 验证证据

- `python scripts/ceo_live_usage.py --selftest` → **ALL PASS**（新增 **6 腿**）：
  - `the split-fill answer reaches the page with its own capital (r2771)`——金额 + 两臂 CAGR 都在那一行；
  - `the published units are not scaled twice (r2771/r2770)`——`loss_pp` 只印 `0.29pp`（不印 `29.00pp`）、`over_3d_pct` 只印 `0.96%`（不印 `96.20%`）；
  - `the tail is printed as days, not folded into the average (r2771)`——5 天 / 2 天都在行内；
  - `the split-fill tier is named apart from the fill-window tier (r2771)`;
  - `the producer's English ticket line is rebuilt in Chinese, not pasted (r2771/r2532)`——面里的英文票面行没有照抄进中文页；
  - `a missing split-fill face prints a refusal, never the number (r2771)` / `a split-fill face on another bar is refused, not re-based (r2771)`。
- `python scripts/ceo_live_usage.py run` → rc0，页面重出（state=RED, rung=RED, cap=20%）。
- `python scripts/ceo_live_usage.py check` → **OK -- the page is at least as new as all 53 face(s) it quotes**（新引用的面自动进清单，无需手改）。
- `python scripts/live_usage_day_words.py check` → **PRINTED_DATES_AGREE rc0**：188 处日期 / 157 条规则 / 0 判不了 / 0 无规则可核（补了 1 条 claim rule，见下）。
- `python scripts/zh_page_prose_census.py` → `hits=6 inherited=6 new=0`（中文页没有新增英文散文）。
- 链腿：`python Tools/s6_chain_bmc.py --only=ceo_live_usage,live_usage_day_words 2771` → **2/2 rc=0**。
- 守卫批：attrition **CLEAN**（4 账本、多处历史缩行 healed）/ pool_dualrun **ZERO-DRIFT**（751 条·streak 51）/ compute_audit rc0 **FLAG:pool_starvation,supply_floor**（既有日历缺口）/ py_watermark **py_low_board_clear**（板清=合法 idle）。

## 自捕（当窗修死）

1. **英文票面行别照抄**：首版把面的 `b_ticket_line`（`"split over 2 fills, each capped at 1% of ADV; ..."`）整句贴进中文页（r2532 的同族病）。修法=按面里同样两个字段（天数 + ADV 上限）用中文重写，并加自检腿钉死「不出现 split over 2 fills」。
2. **带日期的句子必须能被核**：出处行的「口径 2026-12-11」落盘后让 `live_usage_day_words` 从 PRINTED_DATES_AGREE 掉到 PRINTED_SELF_DATED（1 处无规则）。按 r2475「有日期没规则=补规则不补解释」，在 `CLAIM_RULES` 里补一条把该日期映射到 `etf_split_fill.evidence_cutoff`，复跑 188/157/0/0 转绿。

## 边界

- 本节印的是**这一档（2.47M / 1% 线）**的实测代价，不是对 20M 那档的推广；两档的曲线在页面上是两条，读者不能互相借数。
- 「最薄腿 5 天」是面在它自己那 5 名上的实测尾巴；CEO 页只说这条尾巴存在，不说今天的 5 名就是同一批名字。
- 本轮的指令句（2 天等权 / ≤1% ADV）来自面的答案块，页面不改写、不追加新的执行承诺。
