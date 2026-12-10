# QA · 宽度书年门缺口与现金腿定价（r2709）

- 面：`scripts/etf_book_width_gate_headroom.py`
- 证据：`results/etf_book_width_gate_headroom.json`
- 中文页：`research/ETF_BOOK_WIDTH_GATE_HEADROOM.md`
- 证据截止：2026-12-09

## 判词

`CASH_LEG_IS_TOO_EXPENSIVE` · w\* = 0.325 · 年化 5.20% · 生产候选线 10.44%（差 5.24pp）

## 自查清单

| 项 | 结论 | 证据 |
|---|---|---|
| 复现门（同一本书） | PASS | N35_R20 漂移 0.000775、N20_R20 漂移 0.001577，均 ≤ 0.5% |
| 判据是否自造 | 否 | Y1–Y4 与 C1 全部 `import` 自 `scripts/candidate_year_gate.py`（冻结），本文件零阈值 |
| 引擎是否重实现 | 否 | 选股/成本/执行全部走 `etf_walkforward_capacity.run_book`，混合只在日收益上做线性组合 |
| 现金腿来源 | 在位 | `data/repo_daily/GC001.csv`（`update_repo.py` 维护），close/100/365 |
| 自检 | 13/13 PASS | `python scripts/etf_book_width_gate_headroom.py selftest` |
| 重读自洽 | CHECK OK rc0 | `check` 重算每档 year_checks 与 verdict、headroom 算术、w\* 是全扫描最大过门权重 |
| 容量口径 | 已披露 | 现金腿不占 ADV，容量按 base/w 放大；w=0 无容量意义（C1 记 None） |
| 生产候选线来源 | 已披露 | `results/etf_nobond_vt.json` → `caliber.production_cagr_lag1_pct` = 10.44%（next-open，与本书同执行口径） |

## 自捉（本轮实弹）

1. **L4c 自检首版把份额算反**——写的是 `need_rest/(need_rest+t2)` 等于 0.70，实际那是「其余五年」的份额 0.30。自检当场判负，改成 `t2/(need_rest+t2)`。
2. **生产候选线首版读不到**——`etf_nobond_vt.json` 的 CAGR 在 `caliber.production_cagr_lag1_pct`（百分数），首版按 `headline.cagr` 找，得 None，判词退化成「无法比较」。修后 `production_line_source` 随面打印。
3. **scan 行首版没存 `years`**——`check` 想重算 year_checks 只能拿到 metrics，等价于自己给自己判绿。补存后 check 真的重算。

## 未做

见中文页「未做」节：期限梯未扫、行业中性化未做（需改选股引擎）、混合不含申赎摩擦、84 期是历史重放。
