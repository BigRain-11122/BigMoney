# QA · r2677 · ETF 书一页纸（tearsheet）推进到 2026-12-09 并过控制臂自证

日期 2026-12-10 04:2x · 机器 bm-c · 轮号 2677

## 本轮动了什么

| 项 | 动作 | 产物 |
|---|---|---|
| 一页纸图 | `python scripts/etf_book_tearsheet.py` 重跑（12-08 面 → 12-09 面） | `results/etf_book_tearsheet.png` / `.json` |
| 控制臂 | 脚本内建：重算 CAGR/Sharpe/maxDD 必须复现已发布 cell（容差 5e-5），否则拒绝出图 | `control_arm.ok = true`，delta cagr/sharpe/maxdd = 0.0 / 0.0 / 0.0 |
| S6 链切片 | `Tools\s6_chain_resume.py run --round 2676 --max-legs 60 --budget-sec 420`（分离启动） | 59 → 82+ 腿（收口时在飞） |

## 读数（evidence_cutoff 2026-12-09 · 1680 bars · 6.93 年）

| 指标 | 本书 | 同 beta 基准 |
|---|---|---|
| 年化 | **11.46%** | — |
| 波动 | 10.49% | — |
| 夏普 | **1.129** | — |
| 最大回撤 | **-10.21%** | — |
| 最差年 | +1.21%（负年 0 个） | — |
| 最差月 | -4.30% | — |
| 正收益月占比 | 61.4% | — |

（同 beta 基准与 excess 读数见 `results/etf_book_order/TICKET-2026-12-09.json#metrics`：book cagr 11.95% / 夏普 1.63 / 回撤 -5.67%，那是**票面账本口径**（k 随票走、含 r 口径差），与 tearsheet 的**生产 cell 口径**（n5_vt08 8% 波动目标）不是同一把尺子，两数不可互换。）

## 诚实边界

1. 本轮只做**同日再生**：tearsheet 从 12-08 的输入推进到 12-09，不是新判据、不是新策略；数字变化仅来自面板多了一根 bar。
2. tearsheet 的 `bars=1680` 与票面账本 `ledger.jsonl` 的 712 行是**两条不同的账**：前者是生产 cell 全窗重算（2020-01 起），后者是票面规则下的前向记账（2024-01 起）。两者不可相减。
3. S6 链切片在收口时仍在飞（`IN_FLIGHT`，done 82/514），本轮不宣称链完成；resident red `lane_source_truth rc=3` 为 moneyflow 源关外因，照录。
4. 整张 889 腿冒烟沿用 01:56 转录，本轮未复跑。
5. `compute_audit` / `py_watermark` / `market_regime` 等 S6 链腿本轮未单独跑（由链切片接手，在飞）。
6. 集团 decisions.md 水位键本轮从 `6b3bd3ad80c3bd5c` 变回 `c10c245eb1408329`：内容上最新批次仍是第 78 批（2026-11-19），零 12 月涉本司新行 —— 变化来自集团仓子树重建提交，不是新决策；按 D-20261026-23 核销零动作并写回水位。

## 结果

- 控制臂复现：**PASS**（delta 全 0）
- 一页纸实物：`results/etf_book_tearsheet.png`（12-09 · 1680 bar）
- 机器人可读读数：`results/etf_book_tearsheet.json`
