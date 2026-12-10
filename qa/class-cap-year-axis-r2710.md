# QA — 宽度书按类封顶 vs 冻结年门（r2710）

- 产品面：`scripts/etf_book_class_cap_year_axis.py`
- 证据面：`results/etf_book_class_cap_year_axis.json`
- 中文页：`research/ETF_BOOK_CLASS_CAP_YEAR_AXIS.md`
- 证据截止：2026-12-09（面板最后一根 bar）

## 判词

**CAP_DOES_NOT_FIX_THE_YEAR_GATE** — 六档封顶里没有任何一档把 Y4（前两年占比）压到 70% 以下；最好的一档（每类最多 5 名、12 名书）也只有 75.88%。

## 六关清单

| 关 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 复现门 | 重推 N35_R20 与发布格的年化/夏普/换手在**发布精度**上一致（相对漂移 ≤0.5%） | join.ok=true；0.1289 vs 0.129 / 0.903 vs 0.903 / 0.934 vs 0.93，三条漂移全 0.0 | PASS |
| 选择规则 | 封顶是硬约束，不得靠补位变回 top-n | selftest L2（四类各 10 名、cap 10 → 满 35 名且无类越 10）、L2b（30/10 两类、cap 20 → 书缩到 30 名）、L3（cap 1 → 4 名） | PASS |
| 位同一 | cap=None 必须与 `W.run_book` 逐点相同 | selftest L9，合成面板最大绝对差 **0.0** | PASS |
| 非平凡 | 封顶真的会换书 | selftest L11（cap 2 → 书 4 名、曲线差 >0）、各档 last_decision_mix 随 cap 变化 | PASS |
| 判词可重算 | 每档 gate 词与档位词都能从落盘读数重算 | `check` 对 6 档逐档重算 `G.verdict` 与 `rung_word`，`CHECK OK` | PASS |
| 年行契约 | 年行带 year/net_pct/cohorts/partial，partial 与 cohorts<4 一致 | selftest L12 | PASS |

## 关键读数

| 档 | 书内名数 | 年化 | 最大回撤 | 最差年(pp) | 前两年占比 | 5% 容量(元) | 年门 |
|---|---|---|---|---|---|---|---|
| base | 35 | 12.89% | -26.08% | -15.46 | 79.52% | 20,808,745 | REFUSE |
| cap15 | 32 | 11.09% | -24.71% | -11.80 | 85.54% | 15,048,941 | CAPACITY_LIMITED |
| cap10 | 22 | 12.05% | -20.65% | -9.00 | 81.20% | 12,641,996 | CAPACITY_LIMITED |
| cap7 | 16 | 10.90% | -22.05% | -8.71 | 82.99% | 11,378,787 | CAPACITY_LIMITED |
| cap5 | 12 | 13.15% | -21.66% | -9.05 | 75.88% | 9,090,896 | CAPACITY_LIMITED |
| cap3 | 8 | 12.95% | -20.00% | -8.07 | 76.74% | 5,952,068 | CAPACITY_LIMITED |

## 自捉

1. **封顶首版是假约束**：写的是「按类取满 n_hold，不够就补位」，补位按分数顺序取，并集恒等于 top-35 —— 曲线逐点相同（L11 首跑即判负）。改成硬约束（书可以变短、权重 1/n_actual）后才有真实差异。
2. **成本档位读法写反**：`rung_word` 首版拿带符号的 `cagr_cost_pp` 直接比 +0.50，于是 -1.00pp 的代价被读成「免费」。改成按绝对值分档，L5 四条腿钉死。
3. **常量归属**：`E.START`/`E.IS_END` 不在 `etf_composite_pf` 里（`START` 在 `etf_walkforward_capacity`、IS/OOS 界在 `etf_book_production.IS_END`），两次首跑即炸，改 import 不复制数字。

## 未做（如实记）

- 未登记链腿/冒烟腿：本轮竞争探针 rc=3（CONTENTION），按 r1907 同树多宿主律共享面零触碰；
- 未跑 S6 链与守护腿（同上）；
- 未做行业级中性化（面板只带资产类别，行业轴是另一件没做的仪器）；
- 成本仍按 10bp 平成本，未叠加冲击。
