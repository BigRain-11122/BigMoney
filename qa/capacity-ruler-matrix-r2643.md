# QA — 容量口径矩阵（r2643）

- 面：`results/etf_book_capacity_ruler_matrix.json`（evidence_cutoff 2026-12-08）
- 脚本：`scripts/etf_book_capacity_ruler_matrix.py`
- 卡：`research/ETF_BOOK_CAPACITY_RULER_MATRIX.md`

## 1. 科学面

| 检项 | 判据 | 实况 | 结论 |
|---|---|---|---|
| 复现门 | 1d ADV p90 容量 vs `etf_book_capacity_rule.participation_ceiling_1pct_adv.flat` | 943,726.7 vs 943,724.7，rel 2e-6（容差 1%） | PASS |
| 数学恒等 | 尾部因子 × 平滑因子 == 合计 | 1.593 × 1.007 = 1.6036 vs 1.6035（round 差） | PASS |
| 单位 | 参与率是 fraction，容量是元 | `floor_participation` 13.31% 与 r2641 现金权重 14.2% 独立对上 | PASS |
| 无未来数据 | ADV 读前一根 bar，20d 窗止于前一根 | `adv_at(back=1)` / `_adv_median(back=1)`；selftest L5/L5b 尖峰钉住 | PASS |
| 缺 ADV 处理 | 计 missing，不清零 | `missing_adv` 字段 + selftest L6 | PASS |
| 引擎交叉 | 容量点上实测 p90 参与率 | 宣称 1.00% / 实测 0.883%（note 已注明非成本腿复现） | 如实披露 |

## 2. 工程面

- `--selftest` **14/14 PASS**（含单位坑 r1292 回归腿、尖峰稳健腿、判词三分支、空输入、表键稳定）。
- `check` 要求 verdict 非空、evidence_cutoff 存在；缺面即 rc2。
- 单文件、零网络、纯本地；`results/` 输出。

## 3. 复用而非重建

| 复用什么 | 出处 |
|---|---|
| 组合/成交序列 | `etf_book_capacity_rule.build_face`（与已发布面同基） |
| ADV 取值口径 | `etf_book_capacity.adv_at(back=1)` |
| 成本/指标 | `etf_composite_pf.metrics`、`etf_book_capacity_rule.curve` |
| 地板常数 | `candidate_year_gate.CAPACITY_FLOOR_CNY`（import，不复制） |

## 4. 已知不足（不掩盖）

1. 测的是 walkforward 5 名书，不是生产候选 nobond_vt08（另一引擎）；限制已在卡中写明。
2. p90/p99 是尾部读数，不能当平均值使用。
3. 引擎交叉腿用 20d 尺子对 1d 成本面，差 12% 属口径差，已逐字注明。
4. 池幸存者偏差与父面同罪。

## 5. 判词

`FLOOR_IS_MULTI_PERCENT` — 2000 万在地板上是 13.2%（20d p50）~ 24.0%（20d p90）的参与率，1% 参与率下 5 名书的容量是 83–94 万。
