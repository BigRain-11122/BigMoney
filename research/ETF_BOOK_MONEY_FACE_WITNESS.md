# 同名钱字段，谁在替隔壁那面作证（r2810 bm-c）

产出：`results/etf_book_money_face_witness.json` ｜ 脚本：`scripts/etf_book_money_face_witness.py`（selftest 16/16）

## 一句话

**钱有证，但只有一半有第二个人作证。** 扫 395 张 `results/etf_book_*.json`，同 bar／同书／同口径下能两面对上的钱字段只有 **4 个**（全部逐字一致、0 分歧）；其余 **5 个只有一张面在印**——包括今天（2026-12-11）那根 bar 上的**钱包上限**。这不是「一致」，是没人能作证。

## 为什么要这件东西

每张面自己的 `check` 只从**自己那份 JSON** 重推自己的判词（r1850：自检只重算自己）。于是「上限 13,881,650 元」「一手地板 4,103 元」这类**钱**的字段被好几张面各印一遍，**没有任何一处机器断言过隔壁那面印的是同一个数**。读者看见两个数时，机器不说话——这一格就是本仪器补的。

## 本窗读数（2026-12-12 11:5x）

| 组（bar / 书 / 口径） | 字段 | 值 | 作证的面 | 判 |
|---|---|---|---|---|
| 2026-12-09 / n_hold=5 / tail120·p5 | `strict_ceiling_cny` | **13,881,650 元** | capital_confirmation + order_capacity_gate | AGREE（gap 0） |
| 同上 | `strict_ceiling_binding` | 席位 **159758** | 同上 | AGREE |
| 同上 | `strict_ceiling_day` | **2026-08-17** | 同上 | AGREE |
| 2026-12-11 / 书未声明 | `one_lot_floor_cny` | **4,103 元** | capacity_ticket + ticket_band | AGREE |
| 2026-12-11 / n_hold=5 | `strict_ceiling_cny` / `_binding` / `_day` | 13,881,650 / 159758 / 2026-08-17 | **只有 thin_day_census 一张** | SOLE（不作证） |
| 2026-12-09 / 钱包 1,000,000 | `invested_notional_cap_cny` | 5,582,325 元 | 只有 capital_confirmation | SOLE |
| 2026-12-11 | `signed_capital_cny` | 1,000,000 元 | 只有 ticket_band | SOLE |

两句话读法：

1. **上限这个数是对得上的**——两张面在 12-09 上逐字相同，且按发布精度（整元、半个元=同一个钱包，r2697）零差。这条不必再怀疑。
2. **但它的「新鲜度」没人作证**：12-11 那根新的 bar 上，只有**一张**面在印上限，而且它印的是同一个旧值，绑定日仍是 **2026-08-17**（距今 113 天）。也就是说「上限有没有随着这两根 bar 变」这件事，机器没有第二个人能回答。

## 判词（跑之前写死）

- `SAME_BAR_MONEY_FIELDS_AGREE`＝组内所有可比同名钱字段一致（本窗）。
- `SAME_BAR_MONEY_FIELD_DIVERGES`＝任一越线 → 逐字段点名两张面与差（真缺陷）。
- `ONLY_ONE_FACE_PER_BAR`＝每一组都只有一张面在印 → 不是一致，是没人作证。

## 口径与方法（可复算）

- 白名单 7 键：`strict_ceiling_cny` / `invested_notional_cap_cny` / `one_lot_floor_cny` / `signed_capital_cny`（绝对额，先舍到整元再比，`CEILING_EPS=0.5`）·`strict_ceiling_binding` / `strict_ceiling_day`（逐字）·`k_allow`（比率 1e-6）。
- **分组键 = (bar, 书, 口径, 钱包)**：书按 `book.name` 或 `book.n_hold` 认，**不拿整份 book dict**；口径只认 `tail_sessions/pct/entry_lag`，不拿整份 caliber dict（内含 rules 文字与只有一张面用的参数）。
- **钱包依赖键**（`invested_notional_cap_cny` / `signed_capital_cny` / `k_allow`）按钱包分组——r2713：同一个键在两个钱包上是两个数，不是矛盾。
- **禁比清单**（写明理由、禁删）：`nav`/`pnl`（各书各账）、`capital_cny`（各面问的是不同钱包）、`typical_largest_cny`/`worst_largest_cny`/`shortfall_to_typical_cny`（各面取不同会话）。

## 未完成 / 如实限定

- 只覆盖 `results/etf_book_*.json` 一族；`docs/live_usage`、`results/cb_*` 等读者面未纳入（同一把尺子可以直接扩，脚本只改 glob）。
- 只有 4 个字段真的被两面对上过：**样本就是这么大**，不是筛选。
- 上证/深证未声明 `book` 的面（如 `capacity_ticket`）只能落在 `book='-'` 组里互比；它们之间相等**不代表**是同一本书。
- 未登记链腿/冒烟腿（本轮 `repo_write_contention` rc3 CONTENTION：另有宿主在写共享面，只做新增文件面；r1907/r1927）。

## 下一步（≤48h）

把「上限必须被两张面在同一根 bar 上同时重印」焊成一条链腿：让 `etf_book_capital_confirmation` 与 `etf_book_order_capacity_gate` 同 bar 重 derive（或让本仪器把 SOLE 当红报出来），否则上限的新鲜度永远只有一个声音。


## r2825 追加：签字钱字段单声 = 红

三个判词之上加第四个 **SIGNED_MONEY_FIELD_UNWITNESSED**：最新 bar 上，CEO 签字所依的四个钱
字段（上限 / 一手地板 / 可投额度 / 签约资本）只要有一张面在印就算红，check 退出 4。

- 只追**最新 bar**：旧 bar 的单声是归档事实，每天重报一遍不产生新信息（r2594 族）。
- 红不带 stale 字样，所以 
un_leg 记账而不会无限重跑；面比输入旧才说 STALE（rc2）→
  那才是重建能治的那一条。
- 2026-12-11 实测：上限 13,881,650 / 绑定 159758 / 绑定日 2026-08-17 三面逐字对上（r2807 时
  只有一个声音，后来被刷新补齐）；一手地板 4,103 两面；**signed_capital_cny 1,000,000 与
  invested_notional_cap_cny 5,582,325 仍各只有一个声音**。


## r2826 追加：一个尺子几张嘴（判词升级为 SIGNED_MONEY_FIELD_SHARED_RULER）

r2825 把「签字钱字段只有一个印者」变成红，然后给下一轮留的活是「再给 invested_notional_cap_cny
找一个印者」。本轮去干这件活的第一个动作是**查有没有现成的第二印者**，结果两头都翻案：

1. **扫描器有盲区**：只扫顶层键。`capacity.invested_notional_cap_cny`（capital_yield）和
   `book.signed_capital_cny`（两张 ceiling 面）这类**书级容器里**的印者整类隐形，于是
   「有一张面抄了它」被印成「只有一张面在印」——r2825 那条红是扫描器造出来的。递归扫描后
   ``invested_notional_cap_cny`` 有 2 张嘴、``strict_ceiling_cny`` 有 4 张嘴。
   （per-name / per-rung 路径带数字下标，是**别的对象**，只披露不参与判词——r2713。）
2. **「多张嘴」不等于「多个人作证」**：新读数是**嘴数 vs 独立声音数**。独立声音=印者里
   不 import / 不读其他印者产物的那些面（生产者脚本的代码级引用：``from scripts import X`` /
   ``import X`` / ``"X.json"``；docstring 里提个名字不算）。

本窗读数（2026-12-11 最新 bar，398 张面扫完）：

| 签字钱字段 | 值 | 嘴数 | 独立声音 | 根 |
|---|---|---|---|---|
| ``strict_ceiling_cny`` | 13,881,650 | **4** | **1** | ``etf_book_thin_day_census`` |
| ``invested_notional_cap_cny`` | 5,582,325 | **2** | **1** | ``etf_book_capital_confirmation`` |
| ``one_lot_floor_cny`` | 4,103 | 2 | 2 | capacity_ticket ＋ ticket_band（真两票） |
| ``signed_capital_cny`` | 1,000,000 | 3 | 2 | ticket_band ＋ ceiling_print_fragility |

铁证（不是靠 import 猜的）：

- ``scripts/etf_book_order_capacity_gate.py:180``：``sc, sc_sym, sc_day = TDC.strict_ceiling(rows, pct=PCT)``
- ``scripts/etf_book_capital_confirmation.py:189``：``sc, sc_sym, sc_day = TDC.strict_ceiling(rows, pct=TDC.PCT)``
- 两张面印的**就是同一个函数在同一天算出来的同一个数**；``etf_book_capital_yield`` 更直接，
  ``inputs.capital_face.sha16`` 钉着 capital_confirmation 的面，把它的 capacity 块整块抄走。

所以 r2810/r2825 那句「上限由三张面共同作证」是**假绿灯**：三张嘴，一根尺子。读者看到三个
一样的数会以为有三次独立计算，实际只有一次。判词因此升到第五个：

- **``SIGNED_MONEY_FIELD_SHARED_RULER``**＝最新 bar 上某个签字钱字段有 ≥2 张嘴，但独立声音 ≤1。
  check 退出 4（r2766：印了红必须非零退出，否则链永远治不好它）。
- 优先级：DIVERGES > UNWITNESSED > SHARED_RULER > ONLY_ONE_FACE_PER_BAR > AGREE。
- 生产者脚本找不到 = 该面进 ``unknown``，不许它冒充一个独立声音（保守方向：宁可红）。

改完之后面自己的自检 28/28（新增 L23 递归可比 / L24 per-name 不冒充书级 / L25 共享尺子=红 /
L26 两个独立声音不红 / L27 无脚本不算独立 / L28 decide 从已发布行重推）。

**本轮没有做的事**：没有去给任何字段补一个真正的第二印者——那要改别人的面的写手；本轮只把
「看起来有三票、实际只有一票」这件事变成链看得见的红。
