# QA — 5 名书容量的「日子口径」接进 CEO 一页纸（r2756）

| 项 | 证据 | 判 |
|---|---|---|
| 产品面 | `docs/live_usage/LIVE-2026-12-11.md` L231-234 新增「这本书的 5 个位置能吸收多少钱」块：票面 **¥12,357,242** 是中位日读数（4166 个决策日里 22.7%、20 天约 4.5 天做得到）；九成日子 **¥4,372,787**；贴执行下限取近 250 个决策日最低 **¥3,705,784**；今天这单 **¥401,694** = 九成日子的 **9.2%**、近窗最低的 **10.8%** | PASS |
| 口径同源 | 页面只读 `results/etf_book_live5_capacity_quantiles.json`（生产者 `scripts/etf_book_live5_capacity_quantiles.py`，generated 2026-12-11T14:04:52+08:00，cutoff 2026-12-10），不重算、不重实现；三个口径（中位日/九成日子/近窗最低）逐字带名 | PASS |
| 禁混读 | 新增行明确写「三种日子是三个口径，不能互相替换」；全史最低 ¥147,221 标为早年薄盘、只作历史说明 | PASS |
| 禁过度解读 | 新增行写「这一行说的是**装得下**，不是**该下**」 | PASS |
| 缺面/异日拒绝 | 自检 L 组两腿：缺面时该行印「缺面不读 0」且不出现票面数；`evidence_cutoff` 改成 1999-01-01 时该行印「不是同一天」且不出现票面数（断言按行域，r2082 口径） | PASS |
| 自检 | `python scripts/ceo_live_usage.py selftest` → **ALL PASS**，其中 r2756 新腿 6/6 PASS（容量按日子标签/份额带分母/今日钱对可执行日而非中位/三口径不可互换/缺面拒绝/异日拒绝） | PASS |
| 页面新鲜度 | `python scripts/ceo_live_usage.py check` → **OK — the page is at least as new as all 52 face(s) it quotes**（新增面自动进入扫描，51→52） | PASS |
| 重生成 | `python scripts/ceo_live_usage.py run` rc0（state=RED, rung=RED, cap=20%, heat=COOL） | PASS |
| 编译 | `python -m py_compile scripts/ceo_live_usage.py` rc0 | PASS |

## 未做（如实记）

- 本块只给「容量这一关」的日子口径；参与率仍是 5% 的闸线，冲击成本没有建模（票面同款约束）。
- 5 名票面容量与 12 名交付卡容量是两本书，页面未合并、未互算。
- 订单卡（`results/etf_book_order/ORDER-2026-12-10.md`）在 r2755 已有同一行，本轮不重复改票面。
