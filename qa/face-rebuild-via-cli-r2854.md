# r2854 — 七张「重算不了」的面，今天全部能被定价：7/7 都在漂

日期 2026-12-13 · 机 bm-c · 轮 2854 · 车道 `scripts/face_rebuild_via_cli.py`

## 问题从哪来

r2851/r2853 用「import 生产者、调它自己的 `build()` 在内存里重算」回答「这张落后的面今天会改数吗」。
七张面被卡在 `NO_BUILD_ENTRY`——载荷在 `main()` 里就地拼就地写，没有内存入口。r2853 的判词是
「它们的处方不是加 stale 分支，是缺一个可复算入口（重构，不是装门）」，于是这七张在账上一直没有定价。

## 本轮做的事（没有改任何生产者）

不重构共享脚本，改用它们**自己的入口**跑一趟、把产物写到临时文件再和已发布面比：

| 车道 | 做法 | 为什么够安全 |
|---|---|---|
| `cli` | 生产者自己支持 `--out=<path>`，直接指向临时文件 | 只多一个参数，生产者自己保证只写那个路径 |
| `shim` | 生产者没有 `--out`：在一个子进程里 import 它，patch `builtins.open`/`io.open`/`json.dump`/`Path.write_text`，**凡是会落进仓内的写一律丢弃**，只把目标面截获到内存 | 测完前后比对目标面的 sha16，被改动即判 `REBUILD_FAILED` 并点名 |

`diff_payload`/`_strip`/`_cutoff` 从 `scripts/harm_face_dry_refresh.py`（r2853）**import**，不抄第二份。

## 读数（`results/face_rebuild_via_cli.json`）

七张面**全部 DRIFT**，没有一张是「只是标签」：

| 面 | 车道 | 判词 | 秒 | 已发布 cutoff → 今日重算 |
|---|---|---|---|---|
| `etf_book_seat_mde` | shim | DRIFT | 108.8 | 2026-12-02 → 2026-12-11 |
| `etf_book_class_weight_by_width` | cli | DRIFT | 67.2 | 2026-12-04 → 2026-12-11 |
| `etf_book_commodity_floor_attribution` | cli | DRIFT | 88.4 | 12-04 → 12-11 |
| `etf_book_resid_repair` | cli | DRIFT | 75.6 | 12-04 → 12-11 |
| `etf_book_width_vol_tradeoff` | shim | DRIFT | 63.6 | 12-04 → 12-11 |
| `etf_book_capacity_ruler_matrix` | shim | DRIFT | 51.4 | 12-04 → 12-11 |
| `etf_book_capacity_production_fills` | shim | DRIFT | 53.1 | 12-04 → 12-11 |

「会变」不等于「差多少」。本轮只对一张面把幅度量到底（其余六张的 `moved_scalars` 在面上留空，如实）：

`etf_book_class_weight_by_width`，cutoff 12-04 → 12-11，**每一档宽度的年化都下移约 0.9–1.2pp**：

| 宽度 | cagr | sharpe | maxdd |
|---|---|---|---|
| 5 名 | 16.25% → **16.16%** | 1.040 → 1.036 | −15.71%（未动） |
| 8 名 | 15.44% → **15.35%** | 1.022 → 1.017 | −15.94%（未动） |
| 12 名 | 14.77% → **14.65%** | 1.018 → 1.011 | −15.10%（未动） |
| 20 名 | 12.98% → **12.88%** | 0.926 → 0.920 | −22.19%（未动） |
| 35 名 | 13.16% → **13.10%** | 0.918 → 0.916 | −25.93%（未动） |

判词 `WIDTH_BUYS_EQUITY` 不变——**结论活着，数字在漂**：读者拿的是 12-04 那次手工跑留下的年化。

## 闸门

- `selftest 17/17`（同值/换数/墙钟键剔除/新键/标量根/r2853 的 None 语义/四种判词 + 每条面对应真脚本与真面 + cli 面必须真带 `--out` + shim 面必须真不带 + cutoff 只读标量 + 未知子命令 rc2 + `moved_scalars` 两边都带）
- `check` rc0 `CHECK_OK faces=7 drift=7 no_drift=0`：面带每张面的生产者 sha16 与已发布面 sha16，任一变动即 `STALE inputs moved` rc3（r1934 同一把尺）
- `published_untouched=True` 七张全真：shim 车道一次都没有碰到被测量的面

## 自捕（三条，都是本窗实弹）

1. **`os.replace` 跨盘失败**：临时目录在 C:、仓在 K:，WinError 17。改成让 shim 直接把载荷写进临时路径，不做移动。
2. **`sys.argv` 被自己吃掉**：驱动为了让生产者的 `main()` 看到 `run`，提前把 `sys.argv` 改成 `[producer, "run"]`，于是随后读 `sys.argv[3]`（载荷出口）越界——rotocol 顺序错了，改成开跑前先把出口路径存下来。
3. **`main()` 签名两种**：四张 shim 面里 `etf_book_seat_mde.main(argv)` 收参数，其余 `main()` 不收。首版统一 `mod.main()`，seat_mde 秒失败（1.6s）；改成用 `inspect.signature` 判有没有必填位置参数再决定传不传。

## 未做（如实）

- 六张面的**漂移幅度**没落面（只记了哪些键动了）；要幅度得再各跑一趟并保留载荷，成本 50–110s/张。
- 两张 cli 面的 `moved_scalars` 是空——字段是本轮中途加的，那两行测量发生在此之前。
- 七张面**一张都没修**：`repo_write_contention` rc3 CONTENTION，共享面禁改（r1907）。
- 本轮**未跑 S6 链**（同因）。
- `knowledge/METHODOLOGY_ASSETS.md` 的新方法一行**待竞争解除后**追加（共享面）。
