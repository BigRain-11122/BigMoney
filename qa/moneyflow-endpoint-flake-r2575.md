# QA — moneyflow 端点抖动面 r2575（bm-c）

被审面：`scripts/moneyflow_datacenter_probe.py`（新）+ `results/moneyflow_datacenter_probe.json` +
`results/moneyflow_endpoint_matrix.json` + `research/MONEYFLOW-ENDPOINT-FLAKE.md`

## 一、重跑门（命令与读数，非自述）

| 命令 | rc | 读数 |
|---|---|---|
| `python scripts/moneyflow_datacenter_probe.py --selftest` | 0 | **19/19 PASS** |
| `python scripts/moneyflow_datacenter_probe.py probe` | 0 | verdict `DATACENTER_GAPS_THE_MISSING_DAYS`；availability `2026-11-23/11-24/12-03 → 0 行`、`2026-12-04 → 5210 行` |
| `python scripts/moneyflow_datacenter_probe.py hosts` | 0 | verdict `PUSH2HIS_FLAKY_BUT_REACHABLE`；flake `5/12`；collector `2/6`；retry `2/10` |
| `python scripts/moneyflow_datacenter_probe.py --check` | 0 | `{"ok": true, "problems": []}` |
| `python scripts/moneyflow_datacenter_probe.py --check-matrix` | 0 | `{"ok": true, "problems": []}` |

## 二、判据覆盖（每条判词都有腿）

- L1–L2 净额层级：`INFLOW-OUTFLOW`，半个配对 → UNMEASURED 不是 0
- L3–L5 同尺子比较：容差内 MATCH / 换口径 MISMATCH / 空值 UNMEASURED
- L6 比率单位**打分不假设**（x1 vs x100，两个都算，无样本时 UNMEASURED）
- L7–L8 缺口口径与 15:30 收盘约定
- L9–L11 面板行/外来 schema/字节推 cutoff
- L12 覆盖缺口**枚举**（6/12 列，中单小单四列 + 两个净占比列在 `ABSENT`）
- L13 字段判词必须有测量支撑
- L14 / L18 陈旧面必须说 STALE；`STABLE` 不能在抖动条下方宣称
- L15 拒绝 / 200 空 data / 正常，三种事实三个词
- L16 缺口覆盖数按缺口日算，不只看最新一根
- L17 市场前缀复用采集器口径
- L19 判词跟随**车道自己的请求形状**（实测反例钉死：裸探针 0/12 而采集器 2/6）

## 三、本轮自捕

1. **判词一度被裸探针绑架**：首版 `matrix()` 用「有没有主机 SERVES_ROWS」定判词，
   于是 14:47 那次六主机全 REFUSED → 印 `PUSH2_FAMILY_REFUSES_EVERY_HOST`，
   而同一时刻采集器原路径已经取到 2/6 完整缺口。**同一分钟，两把尺子，两个相反结论** ——
   把判词改成跟随 `collector_ok_share`，并加 L19 把这条反例钉成腿；
   `--check-matrix` 也加了对偶断言（REFUSED 判词 + 采集器有成功率 = 自相矛盾）。
2. **`--check` 首版没有 STALE 臂**：只比 `missing_trading_days` 会天天算对，
   面板推进之后仍然说自己新鲜。补 `panel_cutoff`/`expected_latest_bar` 两条 STALE 判据
   （r2475 契约：说不出 STALE 的红，链永远治不好它）。
3. **`build_*` 未构造完就解包**一类错误本轮未犯，但 `dc_row_to_panel` 的「半个配对」
   必须显式挡（L2）——直接把 `INFLOW-OUTFLOW` 里任一 None 当 0 会静默把
   「没量」写成一笔净额。

## 四、边界（不宣称）

- 未写面板、未补任何缺口日（竞争窗 rc=3：只落新增文件面）。
- 抖动率是两次时段抽样，不是全天画像。
- datacenter 报表的 `RATIO` 单位未定（无可比同日样本），工具两假设并列不出判词。
- 与 peer 共享的两张研究卡（`research/ARBITER-BOARD.md` / `research/ETF-BOOK-GRID-FLOOR.md`）
  本轮未碰。
