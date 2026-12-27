# r2902 · 冒烟 3 红治愈：k_allow 独立尺 / 见证面重建 + 一个「check 会写盘」的门

日期：2026-12-27 19:20–19:55（bm-c）
说明：19:00 的 r2902 窗口在分离冒烟 `results/_smoke_r2902b.out.txt` 在飞时死亡（无 commit，state 停在 2901）；本轮接手同一轮号。

## 起点 · r2902b 冒烟（967 腿 / 964 过 / 3 红，@2026-12-27T19:24:05）
1. `product: etf_book_day_delta (published verdict still re-derives)` exit=1 — `check STALE: LIVE-BOOK-20261227.json moved since this face priced it`
2. `product: k_allow gets a second path that never builds the ceiling` — `STALE: an input was written after this face — rebuild it`
3. `product: the witness counts the independent voices behind one money field` — `STALE: 2 input face(s) written after this one (newest=etf_book_day_delta.json)`

## 三条红怎么治的
- **day_delta**：死窗前一轮 19:12:52 已用链腿刷新（`etf_book_day_delta_write` + `etf_book_day_delta`）；冒烟那一腿在 19:01 早于刷新时点。复验 `etf_book_day_delta.py --check` rc0 → `verdict=DATA_ADVANCED moved=10905 unexplained=0`。
- **k_allow 独立尺**：`run` → `K_ALLOW_TWO_PATHS_AGREE bar 2026-12-25 k_allow 5.582325013 (binding 159758 on 2026-08-17) ceiling 13,881,650 k_used 0.402137 rel_diff 0.000e+00 n_hold 5`；`check` rc0；`selftest 13/13 PASS`。
- **见证面**：`run` → `CHECK OK verdict=SAME_BAR_MONEY_FIELDS_AGREE rows=12 divergences=0 witnessed=6 sole=6`。

三条链腿复验：`python Tools/s6_chain_bmc.py 2902 --only=etf_book_day_delta,etf_book_kallow_independent_ruler,etf_book_money_face_witness` → **3/3 rc0**。

## 根因 · 一个「check 会写盘」的门让读它的见证面永远过期
- `smoke_test.py` 的 witness 腿（原 line 18552）排在 preflight 腿（原 line 18730）**之前**；而 `etf_book_preflight.py` 的 `main()` 根本不看子命令——`python scripts/etf_book_preflight.py check` 走 `run()`，**每次重写** `results/etf_book_preflight.json`。
- witness 的过期判据（r2822 族）：`results/etf_book_*.json` 里任一文件 mtime 比见证面新 → `STALE`。于是同一次冒烟里 preflight 刚写完，下一次冒烟 witness 必红——r2901 / r2902 / r2902b 三次连续红（newest 分别是 `etf_book_grid_floor.json` / `etf_book_grid_floor.json` / `etf_book_day_delta.json`；19:24:02 那一次 preflight 写入也在 3 张之后）。
- 附带：死窗前一轮在冒烟在飞时并发写面（19:05 grid_floor / 19:12 day_delta）——r1907 同树多宿主律自己踩到，把 witness 推旧。

## 修法（3 处代码）
1. `scripts/etf_book_preflight.py`：拆出 `_payload()`；新增只读 `check_published()`。`check` 现在内存重算并对比已发布面：inputs sha16 变了 → `STALE` rc2；`overall`/`rc`/`checks` 不等 → `CHECK FAILED` rc3；一致 → `check OK … as published` 并原样返回 gate 自己的 rc（FAIL→1、WARN_PASS/PASS→0）。**不写盘**（实测 `check` 前后 mtime 不变：2026-12-27 11:24:02 UTC）。`run`（链腿无参数）照旧发布。
2. `smoke_test.py`：witness 腿移到该腿表**末尾**（所有写 `results/etf_book_*.json` 的腿之后；链侧本来就对：preflight 腿 569 < witness 腿 572）。
3. `scripts/book_pair_years.py`（死窗前一轮的改动作认领）：`year_slices(..., year_ends=)` 用交易所日历把「末 bar 早于该年最后交易日」的年份标 partial（2026-12-25 时 238/243 bar=97.9% 仍判 partial）；`selftest 25/25 PASS`（新 L24/L25）；`check` rc0（7 年 · `DIVERSIFICATION_CUSHIONS_CB_DOWN_YEARS`）。

## 复验
- `etf_book_preflight.py --selftest` → **19/19 ALL PASS**；`check` → `check OK: WARN_PASS rc=0 (7 checks) as published` rc0，文件未被改写。
- `book_pair_years.py selftest` → **25/25 PASS**；`check` rc0。
- `smoke_test.py` `py_compile` rc0；witness 腿只出现一处（列表末尾）。
- 新全量冒烟 `_smoke_r2902c.out.txt` 19:33:16 分离启动（本轮收口时在飞；结果由下轮 S1 采信）。

## 未验证 / 留账
- `_smoke_r2902c` 结果未收（在飞，~24 分钟）。
- 链侧同族顺序病未修：三条独立尺（`etf_book_ceiling_independent_ruler` 腿19 / `etf_book_kallow_independent_ruler` 腿20 / `etf_book_thin_day_census` 腿21）仍在活书写手 `etf_book_ceo_page`（腿287）之前，每次 live book 换代后落后一根 bar；但 `thin_day_census` 被 22/26/30/32 等下游读，整簇后移会连带约 30 条腿，本轮未动。
- 死窗 r2902 的 18:16–19:12 一批链腿刷新面（约 90 件）未逐面复检、未提交，留在工作树。
