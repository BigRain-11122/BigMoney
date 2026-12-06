# 供给闸的「不可裁」，是书的性质还是它印的那把尺子的性质（r2548 bm-c）

## 一句话

REFUSAL_SURVIVES_ON_EVERY_PHASE —— 选举出的尺子（`years_for_half`，线 ≥ 3）对有相位集的 3 本书全部 **5/5 相位同词拒收**；而回执印的那把尺子（`net_top2_share`）在 2 本上相位侧别是混合的。「UNADJUDICABLE_PHASE」是一句关于那把尺子的话。

## 为什么这一面有必要

供给地板连红，理由是「日历面：候选全被拒或不可裁」。r1429 已经证明了**拒本身是真的**（在选举出的半衰期尺子下同样成立），但它每本书只读一次——读的是相位门的**中位表**。于是「不可裁」这三个字到底是说书，还是说那把被取消资格的尺子，纸面上分不开。本面把两边并排：同一批相位，先按选举尺子读，再按印出的 Y4 读。

## 规则（跑前冻结）

```json
{
 "question": "the calendar refuses these candidates as UNADJUDICABLE_PHASE on the ruler it prints -- does the ruler the election chose refuse them just as hard, and does that refusal hold on every phase?",
 "elected_ruler": "etf_book_admission_ruler_election.elect() (called, never retyped)",
 "line": "etf_book_year_caliber.CALIBERS[elected] (imported, never retyped)",
 "phase_set": "results/etf_book_phase_gate.json::books[].phase_rows[] (the gate's own five starts)",
 "single_phase_books": "results/etf_book_year_gate/YEAR-GATE.json::books[].years (no phase set)",
 "words": {
  "REFUSAL_IS_PHASE_STABLE": "every readable phase says REFUSE",
  "ADMITTED_ON_EVERY_PHASE": "every readable phase says ADMIT",
  "REFUSAL_IS_PHASE_LUCK": "readable phases disagree",
  "SINGLE_PHASE_READING": "the book has no phase set in the published receipts",
  "UNREADABLE": "a phase lacks the elected caliber's value"
 },
 "degeneracy_guard": "|net|/gross <= 0.50 prints next to every reading (r1429)",
 "not_a_verdict": "this face neither admits nor refuses anything; the gate lines and the production book are untouched"
}
```

## 读数（选举尺子 `years_for_half`，线 3）

| 书 | 相位 | 选举尺子逐相位 | 同词拒收 | 值域 | 退化相位 | 印出的 Y4 逐相位 | Y4 判词 |
|---|---|---|---|---|---|---|---|
| nobond_vt08_adopted | 5 | 1/2/2/2/1 | 5/5 | 1~2 | 0 | 0.7066/0.7751/0.7914/0.7962/0.8203 | REFUSAL_IS_PHASE_STABLE |
| nobond_base | 5 | 2/2/2/2/2 | 5/5 | 2~2 | 0 | 0.7001/0.6678/0.8467/0.8758/0.8543 | REFUSAL_IS_PHASE_LUCK |
| nobond_vt08_floor_050 | 5 | 2/2/2/2/1 | 5/5 | 1~2 | 0 | 0.6624/0.7287/0.7819/0.7982/0.8304 | REFUSAL_IS_PHASE_LUCK |
| all_classes_published | 1 | 1 | 1/1 | 1~1 | 0 | 0.8048 | SINGLE_PHASE_READING |

## 供给日历上的候选，本面覆盖到什么程度

| 候选 | 日历判词 | 不可裁的原因 | 本面覆盖 |
|---|---|---|---|
| nobond_vt08_adopted | UNADJUDICABLE_PHASE | phase_spread_wider_than_margin | 是 |
| nobond_base | UNADJUDICABLE_PHASE | phases_disagree_on_verdict | 是 |
| nobond_vt08_floor_050 | UNADJUDICABLE_PHASE | phases_disagree_on_verdict | 是 |
| all_classes_published | CONDITIONAL | - | 是 |

## 本面能定什么、不能定什么

- 能定：**同一本书在相位集上换尺子会换出不同的「可裁性」**。Y4 在 2 本上是相位混合（一侧过线一侧不过），选举尺子在这 2 本上 5/5 同词拒收；所以「UNADJUDICABLE_PHASE」是一句关于 Y4 的话，不是关于这些书的话。
- 能定：这些拒收不是记录太短的产物——7 年记录高于半衰期尺子的长度地板 5，同 r1429 的证人读数一致。
- 不能定：这不构成「因此该拒」，也不构成「因此该采纳」。它只说明：如果按选举尺子读，供给地板的红是**稳定拒收**，动作是换书或重做书；如果按印出的 Y4 读，供给地板的红是**样本噪声**，动作是改闸。两个动作不同，而现在的纸面把读者指向后者。
- 规则变更（把选举尺子的词印进日历回执）是准入规则变更，归采纳轮，不在本面。

## 限制（印在面上）

- 相位集就是闸自己的五个周起点：一周的位移把同一批 bar 重新装进不同日历年，五个同词读数不是五个独立样本
- 每个数都从已发布的回执里读，本面不重定价任何东西
- 退化相位（|net|/gross <= 0.50）印 1 的理由与「一年书」相同——必须与 net/gross 列并读，不可单看
- 本面不改任何线、任何准入、任何生产配置

## 复跑

```
python scripts/etf_book_elected_ruler_phases.py selftest   # 离线
python scripts/etf_book_elected_ruler_phases.py check      # 0.2s
python scripts/etf_book_elected_ruler_phases.py run
```

## 消费面（r2550 接线）

- `scripts/compute_audit.py::supply_floor_why` 把本面的判词抄进供给地板的 `what_would_move_it` 与
  `phase_stability_measured`（字段：ruler / line / printed_reason_ruler / books[].refuse_n 等），
  只有 `refuse_n == phases` 且 `admit_n == 0` 的书才算「相位稳定拒绝」——判词词条本身不承重。
- `scripts/daily_report.py` 从同一份结构化字段生成中文句（不粘贴英文原句，r1582 腿），
  所以 CEO 日报的「供给底线为什么红」现在会写明：换届尺子下三本 5/5 全拒、页面印的 Y4 只让其中两本看着像运气。
- 本面仍是观察面：两个消费方都只搬运，不改线、不改准入。
