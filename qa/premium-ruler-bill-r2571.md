# QA — 溢价两种口径下的钱（r2571）

面：`scripts/etf_book_premium_line_class.py`（r2570 建，r2571 加账单段）
产物：`results/etf_book_premium_line_class.json`、`research/ETF_BOOK_PREMIUM_LINE_CLASS.md`「两种口径下的钱」节

## 一、要解决的缺陷（出生地：r2570 的判词句）

r2570 印的是「分支的钱 = 6,210.21 元」。那其实是这条腿付出的**全部溢价**；一条线只能判「超过线的那一截」，线以下的溢价换哪把尺子都照付。用全额说「两条尺子争论的钱」，会把两者本来一致的部分也算成争议——算术错，不是行情分歧。

## 二、改法

- 每股 1pp 折多少钱不靠溢价做分母：票据自身满足 `premium_cny = premium_pct/100 × amount`，所以 **1pp = amount/100**（当班 861.50 元/pp）。溢价接近零时用溢价做除法会炸，是本类假精度的来源。
- 新增 `ruler_bill(legs)`：按线求和 `max(0, premium − line)`，两条线各算一张账单：
  - `cny_above_published_line`（3.0pp 口径）
  - `cny_above_class_line`（类 p95 口径）
  - `cny_the_rulers_argue_about` = 前两者之差
  - 类未标定的腿进 `legs_with_no_class_line`，并让判词退到 `CLASS_BILL_PARTIAL_UNMEASURED`（不得当成零账单）。
- 判词四态：`NO_TICKET` / `CLASS_BILL_PARTIAL_UNMEASURED` / `CLASS_RULER_RETIRES_THE_WHOLE_BILL` / `BOTH_RULERS_BILL_THE_SAME` / `CLASS_RULER_KEEPS_PART_OF_THE_BILL`。

## 三、自捕（写段时自己踩到的）

1. **L14 首版写错**：我用「4.0pp 越过 3.0 与 3.5」当「两条线账单相同」的例子——实际超线部分 1.0pp ≠ 0.5pp，两把尺子并不一致。自检立刻判负，改成 2.0pp（两条线都不越）才是真正的「同账单」。教训：把「同一侧」写成「同一账单」，是把定性直觉当算术用。
2. 账单字段必须与「整笔溢价」并排打印且互不替代：`cny_argued_by_the_disagreement` 保留（仓位规模读数），新增 `cny_argued_note` 指向正确的口径，避免读者把规模当争议额。

## 四、验证（重跑门，非自述）

| 项 | 结果 |
|---|---|
| `--selftest` | **31/31 PASS**（新增 L11–L14：1pp=amount/100、超额≠全额、未标定类不落零、同侧不等于同账单） |
| `run` | rc0，`CLASS_RULER_RETIRES_THE_WHOLE_BILL` |
| `--check` | rc0 `{"ok": true, "problems": []}`（并新增账单判词与类账单的一致的断言） |
| 链腿 `--only=etf_book_premium_line_class` | rc0，33.1s |

## 五、当班读数（证据）

票据会话 2026-12-04，五腿各约 8.6 万元：

- 付出溢价合计 **5,018.81 元**
- 绝对线认领 **3,625.69 元**（159655：超线 4.21pp × 861.50）
- 类线认领 **0.00 元**（7.21pp < 跨境类线 7.64pp）
- 两条尺子争论 **3,625.69 元**

## 六、本面不主张

- 不主张换腿该做、不主张溢价回归（承 `etf_book_premium_choice` / `etf_book_premium_persistence`）。
- 不主张 159655 的分母已证（上游判 `STRETCHED_ON_UNPROVEN_NAV`）。
- 类线样本薄（跨境 6 只）、面板止于 2026-09-24，与 r2570 同族局限未消。
