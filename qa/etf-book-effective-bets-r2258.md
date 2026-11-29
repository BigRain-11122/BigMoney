# QA — etf_book_effective_bets (r2258, bm-c, contention round)

验收对象：`scripts/etf_book_effective_bets.py` + `results/etf_book_effective_bets.json` +
`research/ETF-BOOK-EFFECTIVE-BETS.md`

## 1. 自检（机制层）

```
python scripts/etf_book_effective_bets.py selftest
=> SELFTEST 23/23   rc=0
```

覆盖：槽位几何（5/1 类=1.00、3+2=1.923、5 类=5.00）、协方差几何（完全相关=1 注、完全独立≈5 注、
分散比 1.00 vs ~2.24）、cap 钩子（cap1 取满五类、每类取最高分）、回填显式上报、
`cap=None` 与 `nlargest` 逐位相同、四态判词每个分支、r2157 负控（只看裸 CAGR 不许定判词）、
杠杆换算系数。

## 2. 面自洽（check）

```
python scripts/etf_book_effective_bets.py run
=> verdict: FREE_DIVERSIFICATION ... rc=0
CHECK OK: page block matches face; verdict recomputes to FREE_DIVERSIFICATION
```

页面 marker 块由面渲染（`render_block`），`--check` 逐字比对；判词由面内 arms+census 重算。

## 3. 行为负控（四条，各自复原后 rc0）

| # | 投毒 | 结果 |
|---|---|---|
| 1 | 页面 `\| 1.92 \|` → `\| 1.93 \|` | rc3 `DOC_DRIFT line 14` 点名字面差异 |
| 2 | 面 `verdict` → `DUMB_BOOK_WINS` | rc3 `DOC_DRIFT line 24`（渲染不一致先红） |
| 3 | 面 `A_published.cagr` 9.28% → 9.99% | rc3 `DOC_DRIFT line 6` 点名单臂数字 |
| 4 | 面+页同步改判词为 `CONCENTRATION_IS_THE_EDGE` | rc3 `VERDICT_DRIFT: recompute says FREE_DIVERSIFICATION` |

复原后 `CHECK OK rc=0` 四次验证。

## 4. 数值对照（复现锚）

- 本书 A 臂在**全档位**口径下 cagr **9.28%** / vol **10.37%** / SR **0.943** / mdd **-12.54%**，
  与 r2257 同波动面引用的 all_classes 8.95%（含 8% 波动目标覆盖）不同源：本面无覆盖层、8bp/边、
  开盘到开盘 —— 读数差异来自覆盖层而非规则差异（本面口径 = `R.open_to_open_equity` 默认参数）。
- `cap=None` 走引擎原生 `select_hook=None` 路径，逐位等于未改动的 nlargest 规则（selftest 腿钉死）。

## 5. 未做 / 未验证（如实）

- S6 链腿与冒烟腿**未接**：两者都在 `Tools/s6_chain_bmc.py` 与 `smoke_test.py`（共享面），
  本轮 contention rc=3 只许新增文件面。
- state 轮号与心跳**未写**：peer 宿主 pid=52748 持有 `state-bm-c.json` / `fleet/machines/bm-c.json`。
- 全量 smoke / compute_audit / dualrun / watermark / attrition 均**未跑**（写共享面）。
- 三臂共享同一段价格史：三种读法，不是三次独立实验。池子是今天名单（幸存者）。
- 同波动列=常数日杠杆、零融资成本、无杠杆上限（三处都对分散臂有利）。

## 6. 结论（可执行）

`FREE_DIVERSIFICATION`：每类槽位上限 2 只，在同波动下 **+1.06 pp** CAGR、回撤 **好 2.80 pp**、
夏普 **+0.096**（10.34% vs 9.28% @ k=1.34x）。每类上限 1 只反而更差（C: mdd -13.18%、
worst year -9.29%）——被迫吃下最差类别的名字，说明分散也有个最优点。
