# QA — 1% 参与率下的分批执行重放（r2769 bm-c）

正身：`scripts/etf_book_split_fill.py` · 产物 `results/etf_book_split_fill.json`
性质：**回答卡 33**（`execution_line_1pct_vs_5pct`）的引擎作业；只读上游面板，写自己的四个文件（脚本/结果/研究卡/本 QA）。

## 它回答什么

同一批决策日（`nobond_vt08`，5 名、20 日调仓、次日开盘、10bp/边、8% 波动目标、2,471,448 元）在四个执行档下的年度净收益与逐腿装完天数：

| 臂 | 口径 | CAGR | 对当日全额 | 最差腿 |
|---|---|---|---|---|
| same_day_uncapped | 发布引擎本来的口径（不计参与度） | 10.35% | 基线 | 1 天 |
| split_1d_at_cap | 当日成交但每腿 ≤1% ADV，超额顺延 | 10.51% | +0.16pp | 5 天 |
| split_2d_at_cap | 两日等权切单 + 1% 上限 | 10.06% | -0.29pp | 5 天 |
| split_3d_at_cap | 三日等权切单 + 1% 上限 | 10.06% | -0.29pp | 5 天 |

## 验证证据

- `python scripts/etf_book_split_fill.py --selftest` → **11/11 PASS**，含：
  - L1：`split=1` 无上限与 `etf_robust_pf.open_to_open_equity(entry_lag=1)` **逐点相等**（max gap 0.00e+00）；
  - L2：上限真的咬住（单日成交 ≤ 5 腿 × 1% ADV）；
  - L3：顺延真的发生且在一个调仓窗内完成；
  - L4：两日拆单恰好第二日收齐；
  - L5/L7：拆单臂与当日臂结果不同，且当日臂不弱于两日臂；
  - L6：**成交 bar 自己的成交额不参与当日额度**（ADV 读决策 bar）；
  - L8：逐腿天数分布函数。
- `python scripts/etf_book_split_fill.py run` → rc0，`evidence_cutoff=2026-12-11`。
- `python scripts/etf_book_split_fill.py check` → **CHECK OK verdict=WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS loss_2d=0.29pp worst_leg=5 repro=0.000pp**。
- 复现腿：本面基线 10.35% 对发布 `results/etf_nobond_vt.json` 的 `nobond_vt08.caliber.entry_lag1_cagr` = 10.35%，差 **0.000pp**（H3 线 0.05pp）。

## 自捕（当窗修死，不留给下一轮）

1. **`%` 格式化撞上字面「1%」**：首跑在写 `answers` 块时 `ValueError: unsupported format character`，四臂已算完但没落盘；改 f-string。教训：给读者印百分数时别用 `%` 运算符拼串。
2. **浮点残差被当成「1 天完成的腿」**：首版把 |Δw|≈1e-12 的残差也算一条腿，3 日臂的逐腿天数中位数读成 1（应为 3）；加 `MATERIAL=1e-6`（约 2.5 元）门槛后中位 3。教训：分布统计先问"这条样本真的交易了吗"。
3. **自检 L2 量错了对象**：第一版断言"首笔订单总成交量 ≤ 5×cap"，而总成交量本来就是整本书（1.0）；改为记录并断言语义正确的**单日最大成交**。
4. **自检 L6 第一版把整张订单拿来比**：成交 bar 的成交额本来就会进入**后续**几天的 ADV 窗口，整单相比必然不等；改为只比"当日那一笔"。
5. 清理了一行无效的 `helper_repair` 兼容代码（`E` 没有该属性）。

## 边界（与卡面一致）

- ADV 是日均成交额，不是盘口深度；开盘吃 1% 日均量在真实盘口可能更贵，未建模冲击。
- 只重放执行，不动信号/持仓/k；k 路径四臂相同（平均 0.6964），现金权重 30.3%。
- 引擎沿用发布书的常数权重约定（约 0.16pp/年的自带再平衡收益，r2738 已量），四臂同源。
- ETF 幸存者票池；窗口 2020 起，2020-2023 段收益低。
