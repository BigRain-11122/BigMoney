# r2825 QA — 签字钱字段单声 = 红（money face witness）

**判据（跑前写死，看结果不改线）**：最新 bar 上，CEO 签字所依的四个钱字段
（`strict_ceiling_cny` / `one_lot_floor_cny` / `invested_notional_cap_cny` / `signed_capital_cny`）
若只有一张面在印，判词 = `SIGNED_MONEY_FIELD_UNWITNESSED`，`check` 退出 4。
旧 bar 的单声不红（归档事实，每天重报不产生新信息）。这是 r2807/r2810 的 next-pointer。

## 本轮实测（2026-12-12 19:2x，cutoff 2026-12-11，398 张面）

| 字段 | 状态 | 谁在印 |
|---|---|---|
| `strict_ceiling_cny` = 13,881,650 | AGREE ×3 | capital_confirmation / order_capacity_gate / thin_day_census |
| `strict_ceiling_binding` = 159758 | AGREE ×3 | 同上 |
| `strict_ceiling_day` = 2026-08-17 | AGREE ×3 | 同上 |
| `one_lot_floor_cny` = 4,103 | AGREE ×2 | capacity_ticket / ticket_band |
| **`signed_capital_cny` = 1,000,000** | **SOLE** | 只有 `etf_book_ticket_band.json` |
| **`invested_notional_cap_cny` = 5,582,325** | **SOLE** | 只有 `etf_book_capital_confirmation.json` |

判词：`SIGNED_MONEY_FIELD_UNWITNESSED`，`check` rc=4，`sole_printers` 点名两张面。

**读数含义**：钱包上限本身已有三个声音（r2807 时只有一个，本轮前后被后来的刷新填上了）；
但「这个钱包签了多少钱」和「在 100 万钱包上能投多少」各自只有一个声音——读者要拿这两个
数字去算仓位，而没有第二张面复读过它们。红不是错误，是缺口点名：要么让第二张面也印这两个
字段，要么让不回答这个问题的面显式声明不适用（沉默被读成了同意）。

## 验证

- `selftest 22/22`（新增 L17 双面见证不红 / L18 旧 bar 单声不红 / L19 非签字字段单面不红 /
  L20 点名唯一声音且 decide() 可重推 / L21 红与分歧都必须非零退出 / L22 输入新于脸=STALE 且
  文本含 stale）
- `chain --selftest 20/20`
- 链路实测：`--only=etf_book_money_face_witness` → 首检 STALE（有输入面比脸新）→ 付 refresh
  rc=0 → 复检仍红 rc=4。**STALE 可自愈、红不会被重建冲掉**，正是 r1345/r2766 要分的两条腿。
- 本轮前 `check` 对 DIVERGE 也 `return 0`（说红不给码，链永远治不好它）—— 一并修掉，L21 钉死。

## 未做（如实）

- 未让 `signed_capital_cny` / `invested_notional_cap_cny` 真的冒出第二个声音（这要改那两张面的
  输出，属它们各自的写手面）；本轮只把缺口变成链看得见的红。
- 链腿首次真实全链跑尚未发生（r2822 全链仍在跑，用的是旧 LEGS）；下次链跑会付它。
- 冒烟腿未注册（共享面，按需另轮）。
