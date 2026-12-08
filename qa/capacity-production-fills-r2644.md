# QA — 生产书容量（r2644）

- 面：`results/etf_book_capacity_production_fills.json`（evidence_cutoff 2026-12-08）
- 脚本：`scripts/etf_book_capacity_production_fills.py`
- 卡：`research/ETF_BOOK_CAPACITY_PRODUCTION_FILLS.md`

## 1. 科学面

| 检项 | 判据 | 实况 | 结论 |
|---|---|---|---|
| 复现门 | 本面 CAGR vs `etf_nobond_vt.json` 的 `nobond_vt08` | 0.1137 vs 0.1137，绝对差 **0.0**（容差 1e-6） | PASS |
| 数学恒等 | `floor_participation == floor × ruler_fraction` 逐格 | `check` 子命令重算 12 格 | PASS |
| 单位 | 参与率是 fraction，容量是元 | 1% 容量 79.6–187.7 万；2000 万地板 10.7%–25.1% | PASS |
| 无未来数据 | ADV 读前一根 bar，20d 窗止于前一根 | 复用 `ruler_matrix._adv_median(back=1)`；selftest L11 尖峰钉住 | PASS |
| 缺 ADV 处理 | 计 missing，不清零 | `fills_missing_adv_any = 0` | PASS |
| 权重路径 | 从引擎 diag 重建 `scale / n_hold` | 与发布 CAGR 逐位一致（复现门即证） | PASS |
| 与父面口径 | 同一 fill 规则、同一 ADV 口径 | `from scripts import etf_book_capacity_ruler_matrix`（零复制） | PASS |

## 2. 工程面

- `--selftest` **12/12 PASS**（含「仓位减半→容量翻倍」闭式 L6、diag 宽度错即抛 L3、首笔从现金起 L2、
  三态判词 L8、`PARENT_ABSENT` 命名态 L10、缺 ADV 计数 L11）。
- `check` 要求：verdict 非空 + evidence_cutoff 存在 + 复现门 REPRODUCED + 地板参与率逐格重算一致；任一不满足 rc2。
- 单文件、零网络、纯本地；`results/` 输出；单次跑 39.9s（84 次调仓 × 1,548 只宇宙）。

## 3. 复用而非重建

| 复用什么 | 出处 |
|---|---|
| 生产书权重路径 | `etf_robust_pf.open_to_open_equity(..., diag=...)` 的 diag 行 |
| 面板/评分 | `etf_composite_pf.build_panel` / `build_score` |
| 价格翻转修复 | `etf_equity_alpha.repair_flips`（169 处） |
| 尺子算术 | `etf_book_capacity_ruler_matrix`（per_fill_ratios / quantiles / capacity_table / floor_participation / verdict_for / spread_decomposition） |
| 指标 | `etf_equity_alpha.stats2` |

## 4. 已知不足（不掩盖）

1. 8% 波动目标的平均仓位（0.697）是**事后**观测；未来仓位分布变化会改变容量。
2. 容量是单名最大参与率口径，组合执行可行性（跳仓/分批）未建模。
3. 20 日中位尺子不是引擎自己的成本面，两者不能互相引用为同一读数。
4. 池为现存 ETF（幸存者偏差），与父面同罪。
5. 一个面板 / 一个 cutoff（2026-12-08）/ 一个成本档（10bp/边）。
6. 未跑 S6 全链（本轮未接腿，见轮报告）。

## 5. 判词

`FLOOR_IS_MULTI_PERCENT` — 生产书 `nobond_vt08` 的 2000 万地板 = 当日 ADV 的 **10.66%/17.39%/20.98%**
（p50/p90/p99）、20 日中位的 **10.76%/18.69%/25.13%**；以 1% 参与率为硬线，容量 **79.6 万~187.7 万**。
与 walkforward 5 名书的容量比 1.22–1.36（p50/p90），p99 达 2.55——尾部集中度不同，不是同一本书。
