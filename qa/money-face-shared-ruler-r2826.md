# r2826 QA — 一个尺子几张嘴（money face witness，判词升级）

**判据（跑前写死，看结果不改线）**：最新 bar 上，一个签字钱字段（`strict_ceiling_cny` /
`invested_notional_cap_cny` / `one_lot_floor_cny` / `signed_capital_cny`）如果有 ≥2 张面在**书级
路径**上印它，但**独立声音 ≤1**（其余印者 import / 读取了别的印者），判词 =
`SIGNED_MONEY_FIELD_SHARED_RULER`，`check` 退出 4。只有一张嘴仍走 r2825 的
`SIGNED_MONEY_FIELD_UNWITNESSED`。优先级 DIVERGES > UNWITNESSED > SHARED_RULER > ONLY_ONE >
AGREE。

## 为什么改这一条（r2825 的 next 是错的）

r2825 的红说 `invested_notional_cap_cny` 只有一张面在印，next 写「给它找第二个印者」。本轮第一个
动作是查有没有现成的第二印者，结果两头都翻：

1. **扫描器有盲区**：老版只扫顶层键。`capacity.invested_notional_cap_cny`（capital_yield）
   与 `book.signed_capital_cny`（两张 ceiling 面）整类隐形 → 「有面抄了它」被印成「只有一张面
   在印」。那条红是仪器造的，不是账上的。递归扫描后 `invested_notional_cap_cny` 有 2 张嘴、
   `strict_ceiling_cny` 有 4 张嘴。
2. **多张嘴 ≠ 多个证人**：所以本轮给每条字段加第二列读数——独立声音数。

## 本轮实测（2026-12-12 19:3x，cutoff 2026-12-11，398 张面，0 坏件）

| 签字钱字段 | 值 | 嘴数 | 独立声音 | 根 / 边 |
|---|---|---|---|---|
| `strict_ceiling_cny` | 13,881,650 | **4** | **1** | 根=`thin_day_census`；`order_capacity_gate→TDC`、`capital_confirmation→TDC`、`capital_confirmation→OCG`、`capital_yield→capital_confirmation` |
| `invested_notional_cap_cny` | 5,582,325 | **2** | **1** | 根=`capital_confirmation`；`capital_yield→capital_confirmation` |
| `one_lot_floor_cny` | 4,103 | 2 | **2** | `capacity_ticket` ＋ `ticket_band`（互不依赖，真两票） |
| `signed_capital_cny` | 1,000,000 | 3 | **2** | 根=`ticket_band` ＋ `ceiling_print_fragility`；`ceiling_binding_quality→ceiling_print_fragility` |

判词：`SIGNED_MONEY_FIELD_SHARED_RULER`，`check` rc=4，`shared_ruler_signed` 点名两个字段。

## 铁证（不是靠 import 猜的）

- `scripts/etf_book_order_capacity_gate.py:180`：`sc, sc_sym, sc_day = TDC.strict_ceiling(rows, pct=PCT)`
- `scripts/etf_book_capital_confirmation.py:189`：`sc, sc_sym, sc_day = TDC.strict_ceiling(rows, pct=TDC.PCT)`
- 两张面印的就是**同一个函数在同一天算出的同一个数**；`etf_book_capital_yield` 更直接，
  `inputs.capital_face.sha16 = ca1f2cbb0e3452de` 钉着 capital_confirmation 的面，整块抄走 capacity。

所以 r2810/r2825 那句「上限由三张面共同作证」是**假绿灯**：三张嘴，一根尺子。读者看到三个一样的
数会以为有三次独立计算，实际只有一次。

## 验证

- `selftest 28/28`（新增：L23 书级容器递归可比 / L24 per-name 不冒充书级 / L25 共享尺子=红且点名根 /
  L26 两个独立声音不红 / L27 无生产者脚本不算独立 / L28 decide() 从已发布行重推 SHARED_RULER）
- `run` rc0（398 面 0 坏件），`check` 重推同判词 rc=4
- 分组口径未动：跨书/跨口径/跨钱包/禁比清单的 16 条老腿全绿；`decide()` 仍是纯函数（只读已发布
  rows，`voice` 块随行落盘）

## 未做（如实）

- 没有给任何字段补一个**真正的**第二印者（那要改别人的面的写手，属另一张面）。
- `strict_ceiling_binding` / `strict_ceiling_day` 两个 tag 字段同样是一根尺子，但它们不在签字钱
  白名单里，本轮不进红（同一张表里读者能看见，判词不管）。
- 只认代码级引用（`from scripts import X` / `import X` / `"X.json"`）作为「依赖」证据；两张面若
  通过共享模块的间接路径共用一把尺子而互不提及，仍会被记成两个独立声音（已知的盲区方向：偏松）。
- 生产者脚本找不到时该面进 `unknown`，不许它冒充独立声音（保守方向：偏严）。
