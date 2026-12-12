# r2833 — 签发本金按「声明」计量，不按「计算」计量

## 现象

见证面 `results/etf_book_money_face_witness.json`（r2825/r2826/r2832）在 2026-12-11 上仍是
`rows=9 / witnessed=6 / sole=3`，剩下这 3 行 sole **全部是 `signed_capital_cny`**：

| 面 | JSON 路径 | 值 |
|---|---|---|
| `results/etf_book_ticket_band.json` | `signed_capital_cny` | 1,000,000 |
| `results/etf_book_ceiling_binding_quality.json` | `book.signed_capital_cny` | 1,000,000 |
| `results/etf_book_ceiling_print_fragility.json` | `book.signed_capital_cny` | 1,000,000 |

r2832 的下轮指针写的是「给剩下三行真单嘴各配第二张独立面」。本轮第一个动作是查这句话能不能照做，
结论是**不能**——而且这个「不能」本身才是本轮要交付的东西。

## 根因：本金不是派生量，是声明量

`strict_ceiling_cny` / `k_allow` 是**算**出来的（r2827/r2829 各造了一遍第二条算法路径，正好适用）。
`signed_capital_cny` 不是：它是 CEO 签的那个钱包，**以字面量形式被手打进去**。

实测声明点（本轮普查）：

```
票卡 results/etf_book_order/TICKET-2026-12-11-card.json
  capital_cny        = 1000000.0
  card_capital_cny   = 1000000.0     ← 同一个文件第二处
  config.capital_cny = 1000000.0     ← 同一个文件第三处
模块字面量 CAPITAL_CNY = 1_000_000.0  × 8
  scripts/astock_veto_holdable_width.py
  scripts/cb_gate_floor_terminal.py
  scripts/defensive_ruler_decision_impact.py
  scripts/etf_book_do_or_wait.py
  scripts/etf_book_late_sheet_price.py
  scripts/etf_book_punctuality.py
  scripts/etf_book_year_concentration_money.py
  scripts/idx_fut_carry_paper.py
```

共 **11 个声明点**。对这样一个量要求「两条独立算法给出同一答案」是范畴错误：
没有任何东西可算，所谓「第二把尺子」只会把同一个字面量再抄一遍——
正是 r2826 记的 `SIGNED_MONEY_FIELD_SHARED_RULER`（不同名字调同一个函数）在声明层的翻版。
照字面执行 r2832 的指针，只会得到一盏「一个声音抄了两次」的绿灯。

真正会坏的是**声明劈叉**：某处被改成别的数（或票卡自己的三处不一致），
此时下游每一张面**仍然各自自洽**，而 CEO 签字所依的钱包悄悄变了。

## 正法：造一张审计面，把独立性量在声明处

新增 `scripts/etf_book_signed_capital_origin.py` → `results/etf_book_signed_capital_origin.json`
+ `research/ETF_BOOK_SIGNED_CAPITAL_ORIGIN.md`。三个臂：

1. **源头**：最新 `TICKET-*-card.json`（按文件名里的日期排序，不按 mtime）的 `capital_cny`；
2. **票卡自身**：`capital_cny` / `card_capital_cny` / `config.capital_cny` 三处必须同值
   ——**缺一处也算劈叉**（缺失不是一致）；
3. **模块字面量**：`scripts/` 与 `Tools/` 里每一行 `CAPITAL_CNY = <数字>` 必须解析成同一个数；
4. **印者**：每张 `results/etf_book_*.json` 顶层或 `book.` 下的 `signed_capital_cny` 必须等于源头。

判词（先冻结后读）：

```
SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS   rc0
SIGNED_CAPITAL_NO_ORIGIN               rc2  没有票卡=拒绝编造钱包
SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT   rc3
SIGNED_CAPITAL_LITERAL_SPLIT           rc3
SIGNED_CAPITAL_FACE_DISAGREES          rc3
SIGNED_CAPITAL_NO_REPRINTS             rc3  印者全没了=回归
```

独立性说明：本面只用标准库，不 import 任何 `scripts/`；**故意排除见证面**
`etf_book_money_face_witness.json`（它转述别的面的数，计进来就是把同一个声音算两遍）。

`check` 只按内容比，不看 mtime（r2522：cutoff 动了喊 STALE，同 cutoff 下数字不等才是 CHECK FAILED），
所以它不会因为上游每轮重写自己而永远陈旧。

## 证据

- `python scripts/etf_book_signed_capital_origin.py selftest` → **14/14 PASS**
  （L8 字面量劈叉红灯可达、L9 印者不一致红灯可达、L7 缺一处算劈叉、L10 无印者算回归、
  L11 半个元同钱包 r2697、L14 见证面不计入印者）。
- `run` rc0 → `SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS origin=1,000,000 arms=3 literals=8 faces=3 disagreers=0`
- `check` rc0 → `CHECK OK: signed capital 1,000,000 元, one origin (TICKET-2026-12-11-card.json),
  11 declaration sites, 3 printing faces, 0 disagreers, bar 2026-12-11`
- 链：`Tools/s6_chain_bmc.py --selftest` **20/20**（腿数 577 → **578**）；
  `--only=etf_book_signed_capital_origin` 实弹 **1.3s rc0**。新腿插在
  `etf_book_money_face_witness` 之后、`ceo_live_usage` 之前（消费者之后、页面之前，r2766）。
- 冒烟：新腿登记于 `smoke_test.py`（与 r2827/r2829/r2825 三条同段）；
  `py_compile` 三件 rc0。**全量冒烟本轮未重跑**——在跑的那张冒烟（pid 16452）是在本次改动
  **之前**起跑的，它的 963 腿不含新腿，下一轮采信全绿后再确认新腿入记录。

## 附带发现（写作纪律·如实）

- 本轮手写的一次性普查探针（严格正则 `^\s*CAPITAL_CNY\s*=\s*[0-9_\.]+\s*$`）只数出 **7** 个模块，
  漏了 `scripts/idx_fut_carry_paper.py`（行尾带注释）。面内的正则允许行尾注释，数出 **8**。
  **临时探针少算了一个声明点**——凡「数声明处」这类摸底，行尾注释必须容许，否则会漏。
- `results/etf_book_ceiling_binding_quality.json` **没有链腿**（链里只有
  `capital_confirmation` / `print_fragility` / `ticket_band`）。本轮没补——它的本金值是常量，
  不影响本面；但它的其它读数可能就此停在旧 bar，属下一轮候选（未证）。

## 未做 / 未证（如实）

- **见证面一个字没改**。它照旧把这三行记为 `SOLE`——那是事实（同一 bar 上确实只有一个印者），
  改判据等于把尺子放松。本面做的是在**另一层**给出问题的正确答案，而不是把 SOLE 抹掉。
- 因此 r2832 指针「给三行各配第二张独立面」**没有按字面执行**，而是被判定为范畴错误后替换成
  声明层普查。若判断有误（即本金其实该由某处派生，而非手打字面量），本面会显得多余——
  反驳方式：指出那个派生源，本面会立刻变成它的第二读者。
- 票卡三个位置为什么要有三份同样的数（`capital_cny` / `card_capital_cny` / `config.capital_cny`）
  本轮没有追历史成因，只保证它们现在一致。
