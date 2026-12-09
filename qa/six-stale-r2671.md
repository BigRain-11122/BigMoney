# r2671 · 六条 STALE 冒烟红按生产者序重 derive + 打破互读漂移环

窗：2026-12-10 00:45 → 01:58（bm-c）
前提：`smoke_reuse_probe` 采信 00:33:13 的 SMOKE_FINISHED（889 legs / 883 pass / 6 fail），不重起。

## 一、六条红 —— 全部是「面比输入旧」，不是错数

| 腿 | 采信时读数 | 根因 | 重 derive 后判词 |
|---|---|---|---|
| `etf_book_entry_price` | exit=3 STALE，面还价 TICKET-2026-12-08 | 票面已到 12-09 | `ENTRY_PRICE_IS_THE_COMMISSION_FLOOR`（一手地板 4,132 / 干净入场 284,900，8 档） |
| `etf_book_ticket_floor` | ok=false TRADABLE 但输入旧 | 上游卡推进 | `TRADABLE_AT_1000000`，残差 0.0927% NAV，零名未成交 |
| `etf_book_capacity_ticket` | exit=1 STALE one-lot floor 4,132.48 | 读 ticket_floor 旧面 | `TRADABLE_IN_EVERY_READ_SESSION`，3/3 档可下 |
| `etf_book_ticket_band` | exit=1 STALE 最新票不是它定价的那张 | 读两源旧面 | `BOTH_LINES_HOLD_AT_SIGNED`，影响 0.4046%，两线同持上限 2,527,000 |
| `etf_book_day_delta` | exit=1 LIVE-BOOK-20261209.json 自定价后动过 | 页被 peer 重画 | `DATA_ADVANCED`（bars 1552→1553、OOS CAGR 12.07→11.95 等 5 处） |
| `etf_book_promotion_provenance` | exit=2 year_gate_vote 字节动过 | 投票面重算 | `CHECK_OK 7 行 / 6 件事 / 2 机制` |

修复顺序即依赖序：**ticket_floor → (entry_price, capacity_ticket, ticket_band) → day_delta → promotion_provenance**。

## 二、级联三条 —— 消费了刚重算的上游

第二轮冒烟（01:10）出 3 条新红：

- `etf_book_permission_vs_size` exit=3 `ticket_floor.json moved`
- `etf_book_supply_gate_decision` exit=1 `STALE 9/10 moved=ticket_permission`
- `capital_union_decision` exit=3 `face drifted ... rerun to republish`

前两条**互为输入**，形成漂移环：

```
permission_vs_size  --(写面)-->  supply_gate_decision.ticket_permission.readers[].sha16
supply_gate_decision --(写 DECISION.json)--> permission_vs_size.sources.supply.sha16
```

任一侧先写，另一侧立刻读出「输入动了」。正解不是改代码放宽口径，而是**钉死收敛顺序**：

1. `supply_gate_decision run`（记录 ticket_floor/band/capital_union 的最新 sha16，写新 DECISION）
2. `permission_vs_size run`（读新 DECISION 写自己的面）
3. 两者各自 `check` → 均 rc=0

`capital_union_decision` 需按裸调用重建（脚本只认 `--check`/`--selftest`，未知词抛错，r2576 判例成立）。

## 三、最终验证

第三轮全量冒烟（分离启动器，pid 34316）：

```
SMOKE_FINISHED: 889 legs, 889 pass, 0 fail (2026-12-10T01:56:00)
```

转录：`results/_smoke_r2671c.out.txt`。

## 四、诚实边界

1. `day_delta` 的 `DATA_ADVANCED` 是该面自己判定「动了数的都有资格动」；若 bar 没动而数动了它会印 `RULER_MOVED`，所以重跑不是抹红。
2. `permission_vs_size` ↔ `supply_gate_decision` 的环**未在代码层消除**，只靠顺序收敛；若链腿乱序重驱仍会双双 STALE。已记下个里程碑：把顺序写进链腿序。
3. 本轮 S6 全链未重驱（轮使命是清红）；`pool_dualrun`/`attrition` 作为守护腿运行。
4. watchdog 任务 S4U 翻转仍被拒（需提权），LogonType 回归面照录。
