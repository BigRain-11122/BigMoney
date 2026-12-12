# r2830 QA — moneyflow 探针的判词不许许诺它没量过的东西

**判据（跑前写死，看结果不改线）**

1. **退役词**：`DATACENTER_GAPS_THE_MISSING_DAYS` 不再由 `verdict_for()` 的任何输入产生
   （网格 = 可服务天数 × 部分服务 × 尺子已评分 × 对齐 × 列覆盖 共 4×3×2×2×2 组合）；
   该词出现在已发布面上 = `check` rc3。
2. **尺子优先**：`ruler_scored=False`（重叠日零行/零可比字段）时，判词**不得**含
   `CAN_FILL` 或 `COVERS`；只能落到 `UNVERIFIED_AGAINST_PANEL` 或更强的否定词。
3. **提问顺序**：`NOTHING_TO_BACKFILL` > `SERVES_NONE_OF_THE_PROBED_GAP` >
   `UNVERIFIED_AGAINST_PANEL` > `IS_A_DIFFERENT_RULER` > `COVERS_PART_OF_THE_PROBED_GAP` >
   `CAN_FILL_PART_OF_THE_ROW` > `CAN_FILL_THE_ROW`——先答「供得上吗」，再答「是同一把尺子吗」，
   最后才答「能补多少」。
4. **句子带数**：`verdict_facts` 三句里的数字（服务天数/探针天数/缺口宽度/重叠行数）必须来自
   被量的 dict；零重叠时第三句必须逐字含 `NEVER been compared`（不是留白、不是 0 行）。
6. **正路不许打破**：全 12/12 列 + 全探针日可服务 + 核心字段全 `AGREES` 仍须产出
   `DATACENTER_CAN_FILL_THE_ROW`（改判词不许把正路也堵死）。
7. **发布面必须自洽**：`servable_days_now` 多于 `probed_days` = rc3；`ruler_scored=True`
   而 `overlap_rows_total<=0` = rc3；判词含 `CAN_FILL*`/`COVERS` 而 `ruler_scored=False` = rc3。
8. **套件接线**：探针只活在链外 = 见证只在链里活、不在回归里活（r2828 同族）。冒烟套件新增一条
   `--selftest` 腿。

## 为什么做这一件

这张面回答的是「money-flow 这条车道还能不能自己好起来」。2026-12-12 那一版的实测是：
4 个探针缺口日里 **1 天**有全截面（2026-12-11，5212 行）、两个重叠日**各 0 行**、
12 个值列里 6 列根本没有、`field_verdicts` 五项全 `UNMEASURED`——而判词写的是
`DATACENTER_GAPS_THE_MISSING_DAYS`，一句把否定事实说成能力的词，且排在尺子问题**之前**。
读者（或下一轮的代理）会把它读成「可恢复」。同一天 20:50 的端点矩阵给的是相反事实：
6 个主机全 `REFUSED`（`PUSH2_FAMILY_REFUSES_EVERY_HOST`、flake 0/12、collector 6 个样本全 None），
面板尾仍停在 **2026-11-20**，rank 面的 `last_stamp` 也是 **2026-11-20**——三条独立读数同向。

## 证据

| 项 | 读数 |
|---|---|
| 自检 | `--selftest` **23/23 PASS**（新增 L20 梯子 / L21 未评分尺子与退役词 / L22 句子带数 / L23 面不许许诺） |
| 改前判词 | `DATACENTER_GAPS_THE_MISSING_DAYS`（`probed=4`、`servable=1`、重叠 0 行、rc0） |
| 改后判词 | `DATACENTER_UNVERIFIED_AGAINST_PANEL`（`probe` rc0，`--check` rc0 `{"ok": true, "problems": []}`） |
| 面新字段 | `probed_days=4` / `servable_days_now=["2026-12-11"]` / `ruler_scored=false` / `overlap_rows_total=0` |
| 三句事实 | 「served 1 of 4 probed gap day(s)…」／「the gap is 15 trading day(s) wide and the probe asked 4 of them…」／「no overlap day returned any row: … NEVER been compared with the panel…」 |
| 端点矩阵 | `results/moneyflow_endpoint_matrix.json` @2026-12-12T20:50 · `PUSH2_FAMILY_REFUSES_EVERY_HOST` · 6/6 主机 REFUSED/ERROR_OTHER · flake 0/12 |
| 直测复核 | `push2his…fflow/daykline` = `RemoteDisconnected`；`push2…clist` = `HTTP 502`（20:49） |
| 套件接线 | `smoke_test.py` 新增 `product: moneyflow datacenter probe (a verdict never promises unmeasured fill)` |

## 未宣称（如实）

- **没有**把面板从 2026-11-20 往前推一根 bar：源家族此刻全拒，这是源侧事实，不是代码缺陷；
  30min spawn 节流 + 自愈门照旧在役，家族恢复后会自动续拉。
- 判词改的是**读数口径**，不是数据本身；`UNVERIFIED` 的意思是「没量过」，不是「量出不一致」。
- 端点矩阵与探针都要联网，读数带时刻；换一小时重跑可能不同（20:4x rank 面曾成功一次）。
- 新冒烟腿在**本轮冒烟起跑之后**才写入 `smoke_test.py`，故本轮那份 961 腿记录不含它，
  下一轮冒烟才把它跑进记录。
