# r2349 · 涨停池四面板解冻（overlap 守卫把「源自相矛盾」读成「源改史」）

日期：2026-12-01 · 机器 bm-c · 轮 2349

## 结论（可核）

| 项 | 改动前 | 改动后 | 证据 |
|---|---|---|---|
| zt 面板尾日 | 2026-11-27 | **2026-11-30** | `data/zt_pool/collected_days.json` cutoff；`zt.parquet` 2,711 行 |
| zbgc / strong / dtgc 尾日 | 11-27 / 11-27 / 11-26 | **11-30 / 11-30 / 11-30** | 同上（dtgc 11-30 为零行日，账本记「问过为空」） |
| 本轮新增行 | — | **+8,814** | `python scripts/update_zt_pool.py` stdout |
| CEO 页市场节 | 「落后 1 个交易日」/ 跌停池 5（11-26） | 截止 **2026-11-30** / 跌停池 **0** | `docs/live_usage/LIVE-2026-12-01.md` L32 |
| 杀跌日读法 | 未判（两池不同日） | **否**（bar 2026-11-30） | `docs/daily_report/REPORT-2026-12-01.md` 市场节 |
| 车道板 | 12 追平 / 2 落后 | **14 追平 / 0 落后** | `results/data_lane_freshness.json` |

## 根因（实况三次拉取）

同一日期 2026-11-27 连续三次拉取 `stock_zt_pool_em`：

```
417 rows / 332 unique codes  (85 rows repeated a code, repeats carry different 涨跌幅)
417 rows / 417 unique codes  (clean)
417 rows / 273 unique codes  (garbled again)
```

旧守卫把这种**自相矛盾的回复**判为「源改史 → 本地不动 → exit 3」，而该检查位于
collect 循环之前、且在第一个端点（zt）失配时直接 `return 3`，所以 zt/zbgc/dtgc/strong
四个端点的**全部前向采集被永久冻结**；同期源对 2026-11-30 一直能干净给出 226 行。

## 修法

1. `reference_rows_consistent()`：一次回复内部重复代码 → 不可作参照 → 重试两次（2.5s）
   → 仍花则 `OVERLAP REFERENCE GARBLED` + **exit 2**（源失败），不再冒充 exit 3（源改史）。
2. 真失配仍 exit 3（同码集改值 = 真改史），并把 `only_local / only_source / membership_same`
   写进 status，让下次读的人不必猜。
3. `_zt_panel_day`：账本问过且源返 0 行的尾日接成 cutoff、count=0、带 `zero_row_day` 注记；
   没问过的日子仍只算缺口（r1149 不破）。

## 自检（离线，无网络）

* `python scripts/update_zt_pool.py selftest` → `all guard cases PASS`
  - 新腿：花回复→重试→源失败；干净回复→放行；同码集值改史→仍拦。
* `python scripts/daily_report.py selftest` → PASS
  - 新腿 1：问过且为空 → cutoff 前移、count=0、带注记；
  - 新腿 2：问过为空但两池仍不同日 → 仍不判（不把「问过」当「同日」）。
* `python scripts/ceo_live_usage.py selftest` → `ALL PASS`（改前 3 红）。
* `python Tools/s6_chain_resume.py selftest` → `19/19`；`status` 冷启动不再 ZeroDivisionError。

## 未做（诚实）

* 全量冒烟未跑（~950s），不宣称红数下降。
* 11-27 的 417 行是源当日本身如此（干净重拉同码集同值），未改动。
* `ths_panel` 仍停 11-27（另一条车道）。
