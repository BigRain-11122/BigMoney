# r2664 QA — 帽面自己说出帽值是哪一天的，合规成本面换回同一把尺子

日期：2026-12-09 17:2x ｜ 机器：bm-c ｜ 轮号：2664

## 一、缺陷出生地（两条，都在「读者拿到的数字」这一站）

### D1：帽面本体不披露自己的铸币日（r2663 只修了读它的时间线页）

- `results/regime_cap_vs_book.json` 的 `clock` 块只有 `asof/regime_asof/cell/regime_state`。
- 时钟面（`results/market_clock/call_latest.json`）从 r2662 起带着 `heat_asof=2026-12-07` / `heat_stale=true`，
  但帽面**一个字都没说**：直接打开帽面的读者看到 `20%` 和 `2026-12-08`，读成「12-08 的一顶帽子」，
  实际是 **12-08 的政体轴 + 12-07 的热度轴**拼出来的混轴读数。
- 出生站：生产者自己的文件面（不是读者页）。r2663 修的是时间线页，帽面本体当时写明「尚未接」。

### D2：合规成本面的控制臂跨了两顶帽子在比（永远红）

- `scripts/regime_cap_compliance_cost.py` 自算的 `total_excess` 是**阶梯帽 20%** 下的合计
  （1,311,053.04 元，逐账户与帽面 `accounts` 对得上），而它取「已出版合计」的路径是
  `under_engine.total_excess_cny` —— 那是帽面**第二判决**、**80% 铁律帽**下的合计（70,009.84 元）。
- 结果：`sum_state=MISMATCH`，`FATAL: control arms failed` → 这条腿每次 `refresh` 都 rc=1，
  链上永远 rc3（STALE）→ 修不好。这正是 r2465 的原形：两个读数不必相等，但必须先落在同一个算术里。

## 二、修法（四处，全部最小改动）

1. `scripts/regime_cap_vs_book.py`
   - 新增 `clock_axis(clock_payload, ladder_cap)` 纯函数，四态：
     `AXES_ON_ONE_DAY` / `CAP_MINTED_ON_STALE_AXIS` / `CAP_FROM_A_DIFFERENT_LADDER` / `CLOCK_FACE_UNREADABLE`；
     缺时钟面时印 `CLOCK_FACE_UNREADABLE`，**不当作「轴一致」**。
   - `collect()` 写入 `clock_axis`，并把它交给 `sentence()`；句子在帽值后面直接印
     「这顶帽子按 2026-12-08 的时钟铸出，但 heat@2026-12-07 落后一天——帽值混着两个日子的读数」。
   - `read_published()` 把 `clock_axis` 透出（读者页要能核这两条日期）。
   - 新增 `excess_at_ladder_cap` = {cap: 阶梯帽, total_excess_cny, n_excess_measured}（同一顶帽的合计，供消费者）。
2. `scripts/regime_cap_compliance_cost.py`
   - 抽出 `_published_sum_arm(cap_face)`：优先 `excess_at_ladder_cap`；只有旧面时才回退
     `under_engine`，且**按对面那顶帽的档位命名**（`under_engine@0.80`）——不同档的合计
     判 `PUBLISHED_ON_A_DIFFERENT_RUNG`（不可比，不是 MATCH 也不是 MISMATCH）。
   - `control` 新增 `published_scope`。
3. `scripts/live_book_day_words.py`（ETF 书页日词面）与 `scripts/live_usage_day_words.py`（CEO 一页纸日词面）
   - 新句子里的两个日期各补一条 claim rule，指回发行它的字段
     （`cap_vs_book.clock_axis.bar` / `.heat_asof`），并按 r2475 补两条「本页按 **D** 的收盘价定价」等既存欠账规则。

## 三、实跑证据（全部本窗实跑）

| 件 | 命令 | 结果 |
|---|---|---|
| 帽面自检 | `python scripts/regime_cap_vs_book.py --selftest` | **56/56 PASS**（新增 7 腿：四态 + 两个句子分支 + 无帽分支） |
| 帽面运行 | `python scripts/regime_cap_vs_book.py run` | rc0，`clock_axis.verdict=CAP_MINTED_ON_STALE_AXIS`，`stale_axes=["heat@2026-12-07"]`，`excess_at_ladder_cap.total_excess_cny=1311053.04` |
| 合规成本面自检 | `python scripts/regime_cap_compliance_cost.py selftest` | **22/22 PASS**（新增 3 腿：同档优先/异档命名/旧键同档） |
| 合规成本面运行 | `… run` | **rc0**（此前 FATAL rc1）；`check ok: 3 account(s) re-priced against 2026-12-08, every printed number matches` |
| 时间线面 | `python scripts/regime_cap_breach_timeline.py check` | rc0 `CAP_MET_ONCE_THEN_RELEVERAGED`（判词不变） |
| CEO 页日词面 | `python scripts/live_usage_day_words.py check` | `PRINTED_DATES_AGREE` — **188/188 日期对上，unmapped 0**（此前 2 处是我这句带进来的） |
| ETF 书页日词面 | `python scripts/live_book_day_words.py check` | `ANCHORED` — claims 16/16 ok，仅剩 2 处诚实 unmapped（`2026-11-18`，来自不在本文档里的 live_quote 面） |
| S6 链（7 腿） | `python Tools/s6_chain_bmc.py --round=2664 --only=…` | **7/7 rc0** |

## 四、诚实边界（未验证）

1. 全量冒烟 889 腿本轮**分离起跑**（`results/_smoke_r2664.out.txt`），收轮时尚未跑完，结果须下一轮读；本轮不声称冒烟通过。
2. S6 全链 513 腿未整链重驱，只逐条跑了 7 条受影响腿 + 2 条守护腿。
3. 帽面的 `clock_axis` 披露**只到帽面与两个日词面**；`daily_report` 与时间线页的对应小节仍引用帽面句子（会继承文字），未逐页核对版式。
4. `PUBLISHED_ON_A_DIFFERENT_RUNG` 只在 selftest 的合成面上验证过；实盘今天是同档（`ladder_cap`），这条分支未在活数据上触发。
5. A 股面板刷新是接管死车道后的续拉（bm-b 心跳停 40 天），本轮只验证到「进程活着 + `_progress.json` 在写」，覆盖是否回到 ≥90% 须下轮读。

## 五、判例归属

- r2465「两个读数不必相等，但要落在同一个算术里」——D2 是它的第二个实弹。
- r1850「静默回退的腿永远不自陈陈旧」——D1 是它的延续（r2663 修读者页，本轮修生产者）。
- r2475「有日期没规则 = 补规则不补解释」——两条日词规则。
