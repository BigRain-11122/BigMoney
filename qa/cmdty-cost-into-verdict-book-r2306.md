# r2306 证据包 · 把已测成本接进判决书的成本行（bm-c）

**日期**：2026-11-30 03:1x–04:2x
**轮次**：r2306
**产物（均在本批提交）**

| 件 | 类型 |
|---|---|
| `scripts/bench_face_verdict_cost.py` | 改：新增 `cmdty_cost_index()`，`price_cell` 增 `cost_index`，`verify()` 增成本面漂移分类，selftest +5 腿 |
| `results/bench_face_verdict_cost.json` / `research/BENCH-FACE-VERDICT-COST.md` | 重派生 |
| `scripts/bench_verdict_book.py` | 改：`face_cost_index` 透传 `measured_costs`，成本行按已测改写，selftest +2 腿 |
| `results/bench_verdict_book.json` / `research/BENCH-VERDICT-BOOK.md` | 重派生 |
| `qa/cmdty-cost-into-verdict-book-r2306.md` | 本件 |

## 要解决的问题

判决书（`research/BENCH-VERDICT-BOOK.md`）的每张商品卡都挂着一行：

> 成本：按 3 bp/边计；无冲击曲线、无保证金资金成本

r2305（`results/bench_cmdty_impact_funding.json`）已经把这两项在 AU/RB/SC 上算了：
价差 0.0356 + 冲击 0.0045 + 资金 0.2087 = **0.2488 pp/年**（250d 臂，k=0.3、保证金 12%），
补上后 8% 目标下超额 1.766 pp/年，面判 `COSTS_WERE_NEVER_THE_GAP`。

判决书仍在说「没有」，这是**读者可读的谎话**——不是算错，是接线断了。

## 判据（先写后跑）

1. **只印不动判词**：`verdict_cost`、`reverify_worth_it`、`price_line` 三者在接线前后逐位相同（selftest 腿 3）。
2. **空即未测，不是零**：成本面缺席时成本行保持原样（`无冲击曲线`），绝不印 0（selftest 腿 5、判决书腿 2）。
3. **漂移分类**：成本面字节变了 → `STALE: measured cost face moved ...`（输入动）；同输入算术不同才是 `CHECK FAILED`。
4. **数字只来自面**：0.2488 等全部读 `results/bench_cmdty_impact_funding.json` 的 `arms[].costs_mid` 与 `excess_vs_bh_scaled_to_8pct_pp.m0.12_k0.3`，不手抄。

## 验证实况

| 门 | 结果 |
|---|---|
| `python scripts\bench_face_verdict_cost.py --check` | **23/23 PASS** rc0（新增 5 腿：接到卡上／三部分+合计+超额全印／不动判词与价行／无面不印不编零／缺席面读成未测） |
| `python scripts\bench_face_verdict_cost.py --verify` | **OK re-derives byte-for-byte (modulo generated)** rc0 |
| `python scripts\bench_verdict_book.py --check` | **43/43 PASS** rc0（新增 2 腿：有实测→印 0.2488 且不再说「无冲击」；无实测→保持原行不编零） |
| `python scripts\bench_verdict_book.py --verify` | **OK re-derives byte-for-byte (modulo generated)** rc0 |
| 页面实锚 | `research/BENCH-VERDICT-BOOK.md:52` 已出现：`成本：按 3 bp/边计；另两项已实测：价差 0.0356 + 冲击 0.0045 + 资金 0.2087 = 0.2488 pp/年（250d 臂）；补上后 8% 目标下超额 1.766 pp/年，面判 COSTS_WERE_NEVER_THE_GAP——成本不是缺口（…；成本取自 results/bench_cmdty_impact_funding.json）`；其余卡（basis_timing_perm / basis_timing_size / census_commodity 等）成本行**保持原样**，因为它们确实没测 |

## 负控（实弹，非纸面）

`--check` 的腿全部是行为腿：腿 3 用同一 payload 分别带/不带 `cost_index` 比较 `price_line` 与 `verdict_cost` 恒等；
腿 5 用不存在的路径喂 `cmdty_cost_index()` 断言返回 `{}`（缺席面不得读成 0）。

## 本件不主张

- 不改任何卡的判词，不改变「不值得再烧」的名单（17/17 不变）。
- 0.2488 是三项之和；r2305 报告里「0.213 pp/年」是另一个口径（净口径），本件只印面自己字段之和。
- 其余商品族卡（`trend_single_*`、`census_commodity`）**没有**逐标的冲击曲线，仍如实印「无冲击曲线」。
