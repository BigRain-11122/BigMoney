# r2676 — 回购面板 12-09 缺口关死（11/11 合约）+ 现金口径带复算

日期：2026-12-10 03:2x（Asia/Shanghai）
机器：bm-c
轮号：2676

## 1. 这一轮关掉了什么

r2673 / r2674 留下的开口是：**回购利率面板 11 个合约里只有 5 个拿到 2026-12-09**，
另外 6 个（GC003 / GC007 / GC182 / R-001 / R-003 / R-007）停在 2026-12-08。
`etf_book_cash_caliber_band` 因此只能停在 12-08 的窗口上。

r2674 收尾记下「采集器节流 30min，last_attempt 写在拉取之前 → 下一次可重试时点 03:18 之后」。
本轮 03:23 起跑 `python scripts/update_repo.py --takeover`，把 6 个落后合约补齐。

## 2. 实跑证据

### 2.1 `python scripts/update_repo.py --takeover`（rc=0）

```
TAKEOVER: declared stale takeover of bm-a repo-rates lane by bm-c -- owner bm-a heartbeat silent 511.5h >= 120min
update_repo -> results/repo_update_status.json
  GC001: +0 rows -> None total None..2026-12-09
  GC003: +1 rows -> 3785 total 2011-05-13..2026-12-09
  GC004: +0 rows -> None total None..2026-12-09
  GC007: +1 rows -> 3785 total 2011-05-13..2026-12-09
  GC014: +0 rows -> None total None..2026-12-09
  GC028: +0 rows -> None total None..2026-12-09
  GC091: +0 rows -> None total None..2026-12-09
  GC182: +1 rows -> 3426 total 2009-01-13..2026-12-09
  R-001: +1 rows -> 3354 total 2012-12-10..2026-12-09
  R-003: +1 rows -> 3290 total 2012-12-10..2026-12-09
  R-007: +1 rows -> 3369 total 2012-12-10..2026-12-09
```

取走（takeover）的依据是：bm-a 心跳静默 511.5 小时 ≥ 120 分钟门槛，属车道属主失联，
按 R31 判例允许他机接管该车道。**这不是在本机越权拉 bm-a 的私有面，是接手一条已死的车道。**

尾行复核（`data/repo_daily/*.csv` 各取最后一行）：

| 合约 | 尾行日期 | 尾行 close |
|---|---|---|
| GC001 | 2026-12-09 | 1.425 |
| GC003 | 2026-12-09 | 1.18 |
| GC004 | 2026-12-09 | 1.325 |
| GC007 | 2026-12-09 | 1.21 |
| GC014 | 2026-12-09 | 1.30 |
| GC028 | 2026-12-09 | 1.375 |
| GC091 | 2026-12-09 | 1.315 |
| GC182 | 2026-12-09 | 1.26 |
| R-001 | 2026-12-09 | 0.925 |
| R-003 | 2026-12-09 | 1.165 |
| R-007 | 2026-12-09 | 1.215 |

11/11 合约全部到 12-09，缺口关死。

### 2.2 `python scripts/etf_book_cash_caliber_band.py run`（rc=0）

```
repo bars 2020-01-03..2026-12-09 n=1680
net 1.7652% (published 1.7652%, err 0.001bp) gross 2.0118% fee drag 24.659bp
{"verdict": "CALIBER_BAND_IS_DECORATIVE", "fee_verdict": "PRINTED_GAP_IS_PARTLY_A_FEE",
 "share_in_band_pct": 1.369, "median_abs_bp": 33.178, "band_50": 33.178, "band_90": 90.678,
 "split": {"total_vs_net_bp": -34.019, "commission_bp": 24.659,
           "rate_difference_vs_gross_bp": -58.678, "recombines": true,
           "commission_share_of_total_pct": 72.48}}
```

`check` 独立复算 rc=0，窗口与 net 一致。

### 2.3 `python scripts/etf_book_idle_cash.py check`（rc=0）

```
bond-free universe 1548, flips repaired 169
book bars 1680 turnover 1.069  cagr 11.4640%
gates {C2 true, C3 true, C4 true, C0 true, C1 true, C0b true} verdict ADMIT
cagr_without 11.46% -> cagr_with 12.05% (+0.59pp), sharpe 1.129 -> 1.181,
maxdd -10.21% -> -10.12%, idle_share 30.33%, cash vehicle net 1.7652%,
CNY/year per 1M = 5,900
```

### 2.4 `python scripts/cash_shelf_inflight_carry.py check`（rc=0）

```
CHECK OK  5 shelves, 17 priced shelf-tier rows, evidence_cutoff 2026-12-09
```

## 3. 守护腿

- `python scripts/pool_dualrun_reconcile.py run` → **ZERO-DRIFT**（合并视图 == 共享 blob，750 项，连绿 51，cutoff 2026-12-09 05:03:19）
- `python scripts/attrition_ledger_guard.py scan` → **CLEAN**（4 本账，3 处历史缩行 healed 照录）

## 4. 诚实边界（本轮没做的）

1. **回购面板跨 12-09 之前的历史没有回填**：本轮只补 12-09 这一根 bar，更早的 gap（若有）未动，
   属采集器 overlap 校验范围之外。
2. **`update_repo` 仍是链上的 resident red（rc=2）**：链按 r1345 不重跑红腿，本轮是**链外手跑**补齐的，
   链记录里那一行仍是红的；下轮若要它转绿须重开一次链起点。
3. **`cash_caliber_band` 的 12-09 不是本轮新推进的**——r2675 已经把它推到 12-09；本轮是
   在回购面板补齐后**复算并自证一致**（net 1.7652%、err 0.001bp），不是新数字。
4. **moneyflow 面板仍落后 13 个交易日**（cutoff 2026-11-20 vs 2026-12-09），
   `update_moneyflow.py` 判「在 20td 回填窗内、非 gapless → 零网络 no-op」；
   这是既有政策，本轮不越权改。
5. **整张 889 腿冒烟沿用 01:56 的转录**（SMOKE_FINISHED 889/889 PASS），本轮未复跑。
6. **链切片 51/514 腿在飞**（pid 2256），收轮时未收尾；余 463 腿留待下一轮。

## 5. 验证清单

| 项 | 结果 |
|---|---|
| `update_repo.py --takeover` rc | 0 |
| 11 合约尾行日期 | 全部 2026-12-09 |
| `etf_book_cash_caliber_band.py run` rc | 0（CALIBER_BAND_IS_DECORATIVE） |
| `etf_book_cash_caliber_band.py check` rc | 0 |
| `etf_book_idle_cash.py check` rc | 0（ADMIT · 6/6 门绿） |
| `cash_shelf_inflight_carry.py check` rc | 0（CHECK OK · cutoff 12-09） |
| `pool_dualrun_reconcile` | ZERO-DRIFT 750 项 · 连绿 51 |
| `attrition_ledger_guard scan` | CLEAN |
| 孤儿面 | 0 |

provenance：全部为本机实测输出（命令行回显 + 落盘 JSON 文件）。
