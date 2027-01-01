# r2905 · 尾日到了不等于面板到了：采集器自己说的「覆盖率不足」要上板

日期：2026-12-27 21:00–21:15（bm-c）｜dept: 数据/工程

## 起点（实测，不是推断）
- `results/astock_daily_update_status.json`（12-26 21:24 写）自己写着：
  `panel.complete=false`、`coverage_pct=25.8`、`coverage_floor_pct=90`、
  `coverage_90=2026-12-11`、`cutoff=2026-12-25`，并附一句
  `cutoff_is = max tail across all per/*.csv -- read coverage_pct/coverage_90 before calling the panel current`。
- 本机盘逐文件实测（5221 个 `data/astock_daily/per/*.csv` 读末行日期）：
  **2026-12-25 有 1346 个（25.8%）**，**2026-12-11 有 3862 个**，其余零散 13 个 →
  最新一根 bar 只有四分之一的票持有。
- 但三条「面板新不新」的读数全绿：
  - `data_lane_freshness` 板：`astock_daily | tail 2026-12-25 | verdict in_sync`（`docs/data_lanes/FRESHNESS.md` 同句）；
  - `results/lane_source_truth.json`：`PASS`（40 文件等距采样的 max 尾日 == expected）；
  - `results/data_lane_tail_certification.json`：`state=current`、`holders=1346 / 5221 (0.2578)`、`thin_tail=false`
    （`THIN_TAIL_SHARE=0.10`，25.8% 过线）。
- 后果面（同一时刻）：`data/cache/p1c_local/meta.json` cutoff 仍是 **2026-12-11**
  （12-12 07:05 建），读它的 `limitup_broken_board_w2_tradable/sellability` 两条链腿
  每趟都答 `STALE: face priced cutoff 2026-12-11, collector settled 2026-12-25`（rc3）——
  写手重画还是同一份 12-11 面板，永远治不好（r2522 族：写手治不了自己读的缓存）。

## 本轮修法（`scripts/data_lane_freshness.py`）
1. 读状态信封时把采集器自己的覆盖率契约带上：`panel.complete is False`
   且 `coverage_pct < coverage_floor_pct` → 行带 `panel_incomplete{coverage_pct, coverage_floor_pct, coverage_90}`。
2. 判词覆盖：`judge()` 给 `in_sync` 且行上有 `panel_incomplete` → **`partial_panel`**（不再绿）。
3. 页面把话说全：verdict 列印
   `; panel incomplete: coverage 25.8% < floor 90% (90% of symbols end 2026-12-11)`。
4. 只认采集器**自己发的**覆盖率数字：`complete:false` 但没发 `coverage_pct` 的
   （`sina_mf`：5230 只里 29 只失败、尾日齐全）保持 `in_sync`，不制造假警报。

## 自证
- `python scripts\data_lane_freshness.py selftest` → **49/49 PASS**（新增 L48 正反两腿：
  覆盖率 25.8<90 → `partial_panel` + 页面句；同形信封无 coverage_pct → 仍 `in_sync`）。
- `python scripts\data_lane_freshness.py run` → rc0；
  `counts={'retired':1,'stalled':3,'behind_1d':1,'partial_panel':1,'in_sync':10}`，
  `astock_daily` 行 `verdict=partial_panel`、`panel_incomplete={'coverage_pct':25.8,'coverage_floor_pct':90,'coverage_90':'2026-12-11'}`；
  `sina_mf` 仍 `in_sync`（对照腿活）；`worst=moneyflow` 未变（partial 行 n_missing=0，不抢 worst）。
- `docs/data_lanes/FRESHNESS.md` 表格行已印上述句子。

## 同轮动作（把 25.8% 当作「没写完」而不是「一个读数」）
- `python scripts\update_astock_daily.py --takeover` → 声明接管（bm-b 静默 1400h ≥ 120min）→
  `spawned detached refresh: panel incomplete at cutoff 2026-12-25 (coverage 25.8%)`：
  分离进程 pid **7248**、`data/astock_daily/_refresh.lock` ts 2026-12-27T21:03:07，
  上一趟 12-26 21:24 因 `source-level block suspected (3 consecutive connection failures)` 自停、todo 4833 留账。
- 本轮只负责「点火 + 让板说真话」；收满由采集器自己的 30min 节流门接着跑（`update_astock_daily` 链腿每趟过门）。

## 未验证 / 留账
- 采集器这趟能否跑完 4833 只（源仍会间歇断连）未验证；它自己会写 `results/astock_daily_update_status.json`。
- 面板回满（coverage≥90%）后 `p1c_local` 缓存（~186s 重建）与两条 limitup 腿的 STALE 才可能转绿，本轮未做。
- 未全量跑冒烟（967 腿 28 分钟）——本轮只动了 `data_lane_freshness.py` 与新面，selftest 49/49。
- `data_cache/p1c_local` 的另一个读者 `divlowvol_panel_freshness` 仍按自己的口径报 `PENDING_SOURCE`，未改（r2386 一尺一家）。
