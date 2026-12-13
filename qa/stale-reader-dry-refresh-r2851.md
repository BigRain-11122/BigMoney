# r2851 · 五条「有人读却永不说 STALE」的面：把标签拆成伤害与标签

轮次：2026-12-13 21:2x–22:2x ｜ 机器 bm-c ｜ 部门：工程/研究
工具：`scripts/stale_reader_dry_refresh.py` ｜ 面：`results/stale_reader_dry_refresh.json`
上游：r2848（29 条候选分成 16 有读者 / 13 死面）→ r2849（按面板 bar 定价 lag）→ r2850（13 死面重定价，5 条真被消费）

## 问题

r2848/r2850 只回答「这条腿的面有没有人读」。剩下的话没人答：**「永不说 STALE」对这 5 条真被读的面，
到底是伤害还是只是标签？** 如果今天按现有面板重算，印出去的数字会不会变？

- 会变 = 读者手里拿的是上一次手工跑留下的旧数（伤害）。
- 不变 = 只是名字旧、读数没动（标签）。

## 方法（不动任何已发布面）

逐面 import 生产者模块，调它自己的纯函数 `build()` 在内存里重算，与盘上已发布面逐键比对；
时间戳类键（`generated` / `machine` / `ts` / `elapsed_sec` / `run_id`）剔除后再比。
唯一写盘物是本工具自己的结果面。

## 读数

| 面 | 判词 | evidence_cutoff | 变动键 | 耗时 |
|---|---|---|---|---|
| `etf_book_width_gate_headroom` | **DRIFT** | 2026-12-09 → **2026-12-11** | 9（baseline / cash_leg / production_line_cagr / repro / gate…） | 54.7s |
| `etf_book_ladder_year_axis` | **DRIFT** | 2026-12-09 → **2026-12-11** | 9（history / join / rungs / sentence…） | 57.3s |
| `etf_book_voltarget_dial` | **DRIFT** | 2026-12-09 → **2026-12-11** | 8（arms / binding / join / money…） | 45.1s |
| `etf_book_capacity_worst_day` | **NO_BUILD_ENTRY** | 2026-12-04 | — | 0.7s |
| `trial_labor_direction_audit` | **NO_DRIFT** | 2026-09-22 | 0 | 0.0s |

判词 `HARM`：5 条里 3 条真会改数，1 条无法内存重算，1 条只是标签。

**具体一处数字**（width_gate_headroom 自报 repro 块，面板 12-11）：N35_R20 复现 CAGR 0.1284 vs 已发布
0.1290（相对漂移 0.465%）；N20_R20（父格）0.1257 vs 0.1268（0.868%）。

## 两条结构性发现

1. **`capacity_worst_day` 没有 `build()`**：payload 在 `main()` 里就地拼、就地写盘。它没法便宜地回答
   「重算会不会变」——这本身是它为什么永远不能说 STALE 的结构原因。要给它装门，只能装输入指纹门
   （比指纹），不能装重算门。它的读者最多（6 处）。
2. **`trial_labor_direction_audit` 是标签不是伤害**：它的证据窗冻结在 2026-09-22，今天重算逐键相同
   → 它缺的是一个「输入动了才喊 STALE」的指纹，而不是重算。给它改措辞是浪费。

## 负控与自检

`selftest 10/10`：L1 同值 / L2 标量变动 / L3 时间戳不算读数 / L4 新增键 / L5 cutoff 取键 /
L6 无 cutoff / L7 只有时间戳漂移必须判 NO_DRIFT / L8 剔除时间戳键 / L9 `(payload, rc)` 元组解包 /
L10 嵌套元组。

`check` rc0 `CHECK_OK verdict=HARM drift=3 faces=5`（面带全部输入面与生产者 sha16，任一变动即 STALE rc3）。

## 自捕四条

1. 首跑在打印 `cutoff_fresh` 时 KeyError（BUILD_ERROR 行没有这个键）——面已落盘，打印段修好；
2. 面里输入键写成 `<face>.json` 而非 `results/<face>.json`，导致 `check` 把五个输入全读成 missing
   （自己抓自己）——改键后 `CHECK_OK`；
3. 有的生产者 `build()` 返回 `(payload, rc)`，首版把它读成根不一致（trial_labor 的 `<root>` 假阳性）——
   加 `_unwrap` 与 L9/L10；
4. `capacity_worst_day` 首版被记成 `BUILD_ERROR`，实际是「无内存重算入口」这一独立事实——单立判词
   `NO_BUILD_ENTRY`，不混进失败。

## 未做（如实）

- 三条 DRIFT 面只测了「会变」，没有把逐键数值差（除 width_gate 的 repro 一处）落进面；
- `capacity_worst_day` 未做指纹门实测；
- 未接链（`Tools/s6_chain_bmc.py` 是共享面，本轮 `repo_write_contention` rc3 CONTENTION 禁止改动）；
- 读者判定沿用 r2850 的文本消费面，不是数据流证明。
