# r2827 QA — 给上限造第二把尺子（上限的独立复算面）

**判据（跑前写死，看结果不改线）**

1. 新面必须在**书级路径**印 `strict_ceiling_cny` / `strict_ceiling_binding` /
   `strict_ceiling_day` / `invested_notional_cap_cny`，且与 `thin_day_census`、
   `capital_confirmation` 在发布精度（整元，0.5 元容差）上逐字段一致。
2. 新面在生产图里必须是**根**：不 `import` `etf_book_thin_day_census`、不读任何
   `results/etf_book_*.json`。证据 = 见证面 `voice` 块里 `strict_ceiling_cny` 的
   `n_independent` 由 **1 → 2**。
3. 两条独立遍历（按名 / 按日）必须给出同一个上限（差 ≤ 0.5 元）；不一致 = 拒绝发布（rc3），
   不许二选一。
4. 见证面判词必须由 `SIGNED_MONEY_FIELD_SHARED_RULER`（check rc4）转为
   `SAME_BAR_MONEY_FIELDS_AGREE`（check rc0），且 `invested_notional_cap_cny` 同步变绿。
5. `check` 必须能自己从原始输入重推同一句话（r1850），输入动了要喊 `STALE`（rc2，含
   "stale" 字样，链才付重建）。

## 为什么做这一件

r2826 的红不是「数字错了」，是「**一面四张嘴**」：上限由 `thin_day_census` 算一次，
`order_capacity_gate` / `capital_confirmation` 各自 `import` 同一个函数，
`capital_yield` 整块抄 `capital_confirmation` 的 capacity。四张面印同一个数，读者看成四次
独立计算——CEO 签字所依的数字底下没有第二个声音。

r2826 的 next 写得很清楚：「给上限造第二把真正独立的尺子（或让下游面别印自己没算的数）」。
选前者，因为后者只是**减嘴**（1 张嘴 = `SIGNED_MONEY_FIELD_UNWITNESSED`，仍然红）。

## 本轮实测（2026-12-12 19:5x，evidence_cutoff 2026-12-11，n_hold=5）

| 读数 | 独立尺子 | 第一把尺子（thin_day_census） | 差 |
|---|---|---|---|
| `strict_ceiling_cny` | **13,881,650** | 13,881,650 | 0 元 |
| 绑定名 | 159758 | 159758 | — |
| 绑定日 | 2026-08-17 | 2026-08-17 | — |
| `invested_notional_cap_cny` | **5,582,325** | 5,582,325（capital_confirmation） | 0 元 |
| 两条遍历差 | **0.0000 元** | — | — |

原始算术（独立尺子自己算的，未取整）：`5% × 22,329,189 / 0.080427 = 13,881,649.819…`

## 见证面前后对照（同一条命令，同一批面）

| 字段 | r2826（改前） | r2827（改后） |
|---|---|---|
| `strict_ceiling_cny` | 4 嘴 / **1 独立** → SHARED_RULER | 5 嘴 / **2 独立** → AGREE |
| `invested_notional_cap_cny` | 2 嘴 / **1 独立** → SHARED_RULER | 3 嘴 / **2 独立** → AGREE |
| 面判词 | `SIGNED_MONEY_FIELD_SHARED_RULER`（check rc4） | `SAME_BAR_MONEY_FIELDS_AGREE`（check rc0） |

新根在 `voice.roots` 里可见：`['etf_book_ceiling_independent_ruler.json',
'etf_book_thin_day_census.json']` —— 两个根互不引用，这是这台仪器能证的最强形态。

## 独立性是怎么被证明的（不是自称）

- 脚本无 `import`、无 `sys.path` 注入、无 pandas；
- 只读两类原始输入：`docs/live_book/LIVE-BOOK-*.json`（ticket 权重 + bar）与
  `data/daily/{sh,sz}<code>.csv` 的 `amount` 列；
- 见证面的生产者图按**代码级引用**（`from scripts import X` / `import X` / `"X.json"`）建边，
  本脚本对 `etf_book_*` 的唯一字符串出现是注释里的名字，不构成边（L27 语义：无引用=根）。

## 验证

- `selftest 11/11`：两遍历一致 / 绑定名=最薄那只 / 绑定日=其最薄日 / 尾 120 截断 /
  bar 之后的行不定价 / 参与率线性 / 现金腿不约束 / 可投额度=上限×k_now /
  两法不一致拒绝发布 / 空书不给零 / 未知子命令 rc2
- `run` rc0，`check` rc0（幂等，0.4s）
- `python Tools/s6_chain_bmc.py --selftest` → **20/20 PASS**（新腿注册在 `thin_day_census`
  之前、见证面之前）
- 实弹点火：`python Tools/s6_chain_bmc.py --only=etf_book_ceiling_independent_ruler` → rc0，
  0.4s，`CHECK OK: ceiling 13,881,650 …`
- `python scripts/etf_book_money_face_witness.py run/check` → 判词 AGREE，check rc0

## 自捕一枚

`ceiling_name_major` 第一版漏了 `weight <= 0` 守卫，自检 L7（现金腿不约束）当场
`ZeroDivisionError`——同一个量在两条遍历里对现金腿的处理不一致，正是「两条路径必须互证」
要抓的那类病。修在 L7 上，不是绕过 L7。

## 未做（如实）

- `invested_notional_cap_cny` 的第二根是同一个新脚本印的（它同时复算 `ceiling × k_now`）。
  对 `strict_ceiling` 这是真独立算法；对 `invested` 它只是「同一张第二个声音的嘴」——
  当 `capital_confirmation` 与它在 `k_now` 上分叉时，见证面会抓 DIVERGE，但**算法上没有第
  三条独立路径**校验 `k_now` 本身（`k_now` 仍只有 live book 一个来源）。
- `strict_ceiling_binding` / `strict_ceiling_day` 是 tag 字段，不进签字钱白名单；本面照样印，
  见证面按 AGREE 对账，但不构成红/绿判据。
- 独立尺子仍用「日成交额」口径（与第一把尺子同一口径假设），不是盘口深度模型；两条遍历
  互证的是**算术**，不是口径。
- 全链（r2822，pid 36344）本轮仍在飞，新腿只做过单腿点火，尚未在完整链记录里跑过一遍。
