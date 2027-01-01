# QA card r2907 — 那 4 天的宽基面板缺口，下一趟写手真的能补上吗（etf_wide_gap_heal_plan）

- 轮：2907（bm-c，2027-01-01 22:3x）
- 部门：数据/工程
- 本轮形态：`repo_write_contention --lookback-min 45` = **rc3 CONTENTION**（同树另有 2 个交互宿主 pid 33300/31912 在写共享面：`research/CB-DUAL-LOW-YOUNG-SLEEVE-*.md`、`results/book_pair_*.json`）→ 按 r1907 同树多宿主律只落**新增文件面**，不改共享面、不重跑 S6 链。
- 证据指针：`results/_repo_write_contention.bm-c.json`

## 问题（r2906 留下的那一半）

r2906 的 `etf_wide_lag_order_witness` 判了 **READER_BEFORE_WRITER**：链的 `cal_audit`（腿 8，rc1 panel_gap）比真正填面板的写手（`update_etf_wide_quote` 128 / `update_etf_wide` 129）早 ~120 腿，所以那条红只是「写手还没轮到」时的状态。但它**没有回答**：写手轮到时，它自己的闸门会不会开门、源上真的有那 4 天吗？写手上一张回执停在 12-26 `noop_fresh`（当时的 expected 只有 12-25，因为日历那时止于 12-25；今天官方日历已延到 2027-12-31，同一道闸读出的 expected 变成 12-31）。两种相反的世界在 cal_audit 那条红上长得一模一样：

- **闸开**：`cutoff_gate` needs=True（或尾补分支）→ 下一趟会真的扫/补 → 红会自愈；
- **闸关**：写手再答一次 `noop_fresh` → 1670 只永远落后（r1634 stranded 形状），红是永久的。

## 本轮实物（新增文件面）

1. `scripts/etf_wide_gap_heal_plan.py`（新，只读，默认探源 3 只、`--no-net` 可关）
   - **不重写任何一条规则**：直接调用写手本人的闸门函数——`scripts.update_etf_wide.universe / load_wide_status / carried_no_trade / panel_cutoff / panel_coverage / coverage_closes_gate / should_tail_retry` 与 `scripts.update_etf_daily.cutoff_gate / expected_latest_bar_date`，复刻 `_run_impl` 走到写盘前的同一步就停（**不碰** `data/daily`、**不碰** `results/etf_wide_update_status.json`）。
   - 源侧只读探针：对 3 只落后样本各取 1 次历史尾（`_fetch`）+ 1 次批量报价（`_quote_fields`），看源自己的尾日期够不够 expected，以及报价面是否已带 expected 的那个交易日（r1634 同晚补尾路径）。
   - 判词：`NO_GAP` / `GATE_OPENS_HEAL_READY` / `GATE_OPENS_QUOTE_PATH_ONLY` / `GATE_OPENS_SOURCE_BEHIND` / `GATE_OPENS_SOURCE_UNREACHABLE` / `GATE_OPENS_SOURCE_NOT_PROBED` / `GATE_CLOSED_LAGGARDS_STRANDED`。
   - 自检 16 腿（含 `decide_action` 对写手原生纯函数 `coverage_closes_gate`/`should_tail_retry` 的 2×5×3 网格镜像腿）。
2. `results/etf_wide_gap_heal_plan.json`（本轮实跑面）
3. 本 QA 卡

## 实跑证据（2027-01-01 22:34）

```
python scripts/etf_wide_gap_heal_plan.py selftest   -> ok=16 fails=[]
python scripts/etf_wide_gap_heal_plan.py run        -> rc0
VERDICT GATE_OPENS_HEAL_READY | action=sweep expected=2026-12-31
        coverage=2.79% laggards=1670 cut=2026-12-24
```

| 项 | 读数 |
|---|---|
| 期望 bar（写手自己的 expected） | 2026-12-31（官方日历末行 2027-12-31） |
| 写手闸门 | `cutoff_gate_needs=True`（"panel cutoff 2026-12-24 behind 2026-12-31"） |
| 覆盖率 / 分母 | 2.79% / 1718（写手自己的 exclusion 集 7 只：`510880_t73` + 5 只源已停 + 1 只静默） |
| 落后只数 | 1670 |
| 覆盖率地板 95% | 未达 → 走 `sweep`（全宇宙 ≈1,724 只） |
| 样本（确定性取首/中/尾） | `sh510010` · `sh588550` · `sz159998` |
| 源历史尾 | 3/3 = **2026-12-31**（可追加：`12-29..12-31` / `12-28..12-31` / `12-28..12-31`） |
| 源报价面 | 3/3 = **2026-12-31** |
| 写手末张回执 | 2026-12-26T21:19:25 `noop_fresh`（那时的 expected=2026-12-25） |

→ **下一趟写手轮的结论**：闸是开的（sweep），源上那 4 天已经在（3/3 历史尾=12-31，3/3 报价=12-31）——那 4 天缺口**不是死账**，会随写手的下一趟扫描自己补上；r2906 那条红会在写手跑完之后翻绿。

旁注（如实记）：`sh510010` 的历史源只带 12-29..12-31（没有 12-28），而它本地尾是 12-25 —— 12-28 是**内部洞**，`merge_tail` 的设计是只追加严格大于本地尾的行、内部洞只披露不补（r1257 律），所以它补完后的尾=12-31 仍达 expected，不影响闸。

## 未做/边界（照实写）

- **没有执行补数**：`data/daily` 是共享面，本轮 CONTENTION 禁改 → 写手那趟（`python scripts/update_etf_wide.py run`，lane owner=bm-c，全宇宙 sweep ≈1,724 只）留下一个争用解除的窗口。
- **未修链序**：给写手之后补一条 `cal_audit` 复核腿（r2903/r2904 范式）要改共享面 `Tools/s6_chain_bmc.py`，同样顺延。
- **未写方法论卡**：`knowledge/METHODOLOGY_ASSETS.md` 属共享面，顺延。
- 全链未重跑（争用律）；链 round 2905 停在 61/582 未脱离（peer 宿主跑的 r2905b 已收，slice 31 腿、rc0=31）。
