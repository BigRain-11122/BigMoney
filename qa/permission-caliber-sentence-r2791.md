# r2791 — 一个代词把两本书合成一本，读者就读到了稳健

**轮**：bm-c round 2801（2026-12-12 09:3x-10:0x）
**面**：`results/etf_book_permission_vs_size.json` → `docs/live_usage/LIVE-2026-12-12.md`

## 事实（都来自生产者自己的字段，本卡不重新判）

`results/etf_book_year_gate/WRAPPER-GATE.json` 的 `books[]` 在同一张年门表上排了三个臂：

| 臂 | 名 | verdict | top-2（含部分年） | top-2（仅完整年） |
|---|---|---|---|---|
| 1 | `plain_book_n5_r20_vt08` | CONDITIONAL | 75.51% | 78.79% |
| 2 | `book_plus_execution_wrapper` | CONDITIONAL | 75.67% | 78.79% |
| 3 | `ticket_construction_plain_plus_overlay` | **ADMIT** | **66.72%** | **77.59%** |

线 70%。第 3 臂是这张票实际记的构造；它的 ADMIT 成立在「部分年算一年」的口径上，只算完整年就到 77.59%，跨过线 7.59pp。

`results/etf_book_supply_gate_decision/DECISION.json` 的 `desk.executed_book.words` 是被判的那本书 `nobond_vt08_adopted`：A/B/P 三口径都是 `CAPACITY_LIMITED`（同词）。它的 `calendar_state` 是另一条判据（`years_for_half` 2 vs 线 3，五相位全拒）。

## 错在哪

`scripts/etf_book_permission_vs_size.py` 的第 5 句把两个对象塞进一个代词：

> 「…（换口径会不会换词）——**在三种口径下这本书都读 ADMIT**，所以它没有资格把词改回 ADMIT。」

`w=permission` 是**第 3 臂**的词（ADMIT）；而「三种口径下同词」是**被判的那本书**的性质（都是 CAPACITY_LIMITED）。一句话里「这本书」换指了两次，读者只会拿走一件事：票面的 ADMIT 三口径都成立。

`scripts/ceo_live_usage.py` 里同一句话有一份手抄副本（L5404 旧文），照抄了同一个错——r2432「同一件事的第二处也要关」。

## 修法

1. 面：加 `ticket_book` 块，把两个口径的读数并排印出来（`top2_share_pct_with_partial_year` / `top2_share_pct_full_years_only`），句子拆成 ①②，各说各的对象，并写明「这张票的许可词是口径事实」。
2. 页：消费 `ticket_book`，同一事实重述（不是照抄句子）。
3. 自检：三条新腿——两口径必须并排且 full-only 更高；被判书的 `words_by_caliber` 必须同词；旧句子字面（「三种口径下这本书都读」）不得再出现。第 4 腿钉住「口径事实」必须真的上了页。

## 附带修掉的一条死锁腿（r2475 族）

`ceo_live_usage.py` 自检里有两腿在 UNMEASURED=0 时互斥：
- 计数腿要求页上印「0 个量不了」——这已经包含子串「量不了」；
- 状态腿又要求「量不了」出现在页上 ⟺ UNMEASURED>0。

于是 UNMEASURED=0 且计数腿通过时，状态腿**必红**（一条不会转绿的闸）。改法：状态腿绑定到逐检查的标记 `**量不了**·<name>`，不再用子串判断。

## 证据

- `python scripts/etf_book_permission_vs_size.py selftest` → 25/25 PASS
- `python scripts/ceo_live_usage.py selftest` → ALL PASS
- `python scripts/ceo_live_usage.py check` → OK（59 面不比页新）
- 页上新句：L169「这张票的词是口径事实，不是这本书的稳健属性…77.59%（含部分年 66.72%，线 70.00%）」
