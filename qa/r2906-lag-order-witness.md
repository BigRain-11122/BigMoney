# QA card r2906 — 面板滞后红能活过它自己的写手吗（etf_wide_lag_order_witness）

- 轮：2906（bm-c，2027-01-01 22:1x）
- 部门：数据/工程
- 本轮形态：`repo_write_contention --lookback-min 45` = **rc3 CONTENTION**（同树另有 3 个交互宿主 pid 33300/26820/31912 在写共享面）→ 按 r1907 同树多宿主律只落**新增文件面**，不改共享面、不重跑 S6 链。
- 证据指针：`results/_repo_write_contention.bm-c.json`；链在飞（上一轮脱离的 `s6_chain_bmc` round 2905，pid 7668，22:17:31 到腿 61/582）。

## 问题（不是猜，是本轮链自己给出的两个红）

`results/_s6chain_progress.bm-c.jsonl` 本轮非零腿只有两条：

| 腿序号 | 腿名 | rc | 读数 |
|---|---|---|---|
| 8 | `cal_audit` | 1 | `results/data_lag_audit.json` verdict=**panel_gap**：expected 2026-12-31，缺 2026-12-28..12-31，覆盖 0.028（48/1717） |
| 11 | `lane_source_truth` | 3 | 同源（moneyflow SOURCE_DOWN 族） |

而把面板真正填上的腿在同一条链的**第 128/129 位**：
`update_etf_wide_quote`（128）、`update_etf_wide`（129）；核心 48 的写手 `update_daily` 在 7（比读者早，所以它自己的 48 个文件已经到 12-31）。

→ 读者（8/11）先于写手（128/129）约 120 腿：**红是同一趟链里「写手还没轮到」时的状态**，而链在写手跑完之后**没有一条复核腿**，于是这条红只能等下一趟链才会翻绿（r2766 / r2903 / r2904 同族）。

## 本轮实物（新增文件面）

1. `scripts/etf_wide_lag_order_witness.py`（新，只读、零网络、零 import 链模块）
   - 复用 `scripts.exchange_calendar_audit.audit` 这把尺子（**不重写判词**），只补它看不见的那一维：读者/写手在链 LEGS 里的**位置**。
   - 链序用 `ast` 静读 `Tools/s6_chain_bmc.py` 的 `LEGS` 字面量（r1737：不 import、不执行，绝不成为起链的后门）。
   - 判词四态：`CALENDAR_CANNOT_JUDGE` / `NO_GAP` / `READER_BEFORE_WRITER` / `WRITER_BEFORE_READER` / `ORDER_UNKNOWN`。
   - 自己踩过并钉死的一坑：`update_daily`（核心 48 写手）在读者之前，若把它也算「写手已先跑」就会把这条红误判成 WRITER_BEFORE_READER——所以**按被审队列选写手**（审到的活跃队列 ≥100 只 ⇒ 归宽基写手 `update_etf_wide*`），并给这一条单独立自检腿。
2. `results/etf_wide_lag_order_witness.json`（本轮实跑面）
3. 本 QA 卡

## 实跑证据

```
python scripts/etf_wide_lag_order_witness.py selftest   -> 8/8 PASS
python scripts/etf_wide_lag_order_witness.py run (1.9s) ->
LAG_ORDER_WITNESS 2027-01-01T22:17:37 verdict=READER_BEFORE_WRITER | missing=4
  order={'cal_audit': 8, 'lane_source_truth': 11, 'update_etf_wide_quote': 128,
         'update_etf_wide': 129, 'update_daily': 7}
  panel: n_symbols=1725 n_active=1717 cutoff_max=2026-12-31 at_expected=48 behind_n=1677
  writer_receipt: results/etf_wide_update_status.json ts=2026-12-26T21:19:25
                  status=noop_fresh panel_cutoff=2026-12-25 expected=2026-12-25
```

旁证（只读扫描，不改盘）：`data/daily` 1725 件的 mtime 分两簇——1669 件停在 2026-12-26 19:19-19:34（r2876 补数那晚），48 件是 2027-01-01 21:10-21:11（`update_daily` 核心 48 那趟）；尾 bar 分布 1669 件 = 2026-12-25、48 件 = 2026-12-31。

## 未做/边界（照实写）

- **未修**：真正让这条红翻绿的修法（在链里给写手之后补一条 `cal_audit` 复核腿，r2903/r2904 范式）需要改共享面 `Tools/s6_chain_bmc.py`，本轮 CONTENTION 禁改 → 留下轮（等争用清）。
- **未写方法论卡**：`knowledge/METHODOLOGY_ASSETS.md` 属共享面，同样顺延。
- 见证面本身不改任何判据、不入链、零判据宣称：它只量「读者腿与写手腿的相对位置」。
