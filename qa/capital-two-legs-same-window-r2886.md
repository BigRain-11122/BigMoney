# QA · capital_two_legs_risk 腿 183 红归因：同一把尺子量了两个窗口（r2886）

- machine: `bm-c` · round 2886 · dept 数据/工程
- files: `scripts/capital_two_legs_risk.py`（selftest 10/10）· `results/capital_two_legs_risk.json`（cutoff 2026-12-25）· `research/CAPITAL-TWO-LEGS-RISK.md`（run 自动重渲染）
- 红面：S6 链 2876 腿 183 `capital_two_legs_risk` rc1 — `ETF full-window rebuild 10.2900 != published 10.3200 (diff -0.03 pp)`

## 归因（不是数字变了，是两个窗口）

- 已发布面 `results/etf_nobond_vt.json` 的 `caliber.production_cagr_lag1_pct = 10.32`，它的 `evidence_cutoff = 2026-12-18`：那是按 12-18 收盘数据算出来的全窗年化。
- 本面重算走 `etf_robust_pf.open_to_open_equity(vol_target=0.08, entry_lag=1)`，面板已推进到 **2026-12-25**——全窗多出 5 个交易日，重算得 10.29。
- 实锤：把重建序列截到已发布面自己的截止日 2026-12-18（1687 天 vs 1692 天）再走 `etf_equity_alpha.stats2`，得 **0.1032 → 10.32**，与已发布逐位一致（差 0.0000pp）。
- 所以红项说的是「两个窗口的年化不同」，不是「引擎复现不出来」。r1934/r2522 的形：**自己的 cutoff 动了就喊 STALE，同 cutoff 数字不等才 CHECK FAILED**；这里 `check()` 的输入移动门（存盘 input_cutoffs.etf_book=12-18 对 live=12-18）看不出这件事，因为重建用的数据是面板，不是那张发布面。

## 改动（最小一处 + 1 条自检腿）

1. 新纯函数 `same_window(ser, cutoff)`：把重建序列截到发布面自己的 `evidence_cutoff`；cutoff 缺失/不可解析/晚于序列末 → 原样返回（返回同一对象）。
2. `build()`：先读发布面拿 `published_etf` 与 `evidence_cutoff`，`A.stats2(same_window(etf_ser, published_cut), ...)` 得可比的 `cagr_pct`；`full_window_check` 增记 `compared_through` / `published_cutoff` / `panel_through` / `panel_cagr_pct`（面板全窗现读 10.29，如实入面，不藏）。
3. 页面句子改为「截到已发布面自己的截止日 2026-12-18 重算 +10.32% 与已发布 +10.32% 差 +0.0000pp（面板现已到 2026-12-25，全窗另读 +10.29%/年）」。
4. `selftest()` 新增 L10：cutoff 截断生效（len 11，末 bar=cutoff 日）＋ None/更晚 cutoff 原样返回。

## 验证（本轮实跑）

| 步骤 | 结果 |
|---|---|
| `python -m py_compile scripts\capital_two_legs_risk.py` | rc0 |
| `... --selftest` | **10/10 PASS** rc0（L1–L9 原腿 + L10 新腿） |
| 修前 `... --check`（链腿 183 日志） | rc1 `ETF full-window rebuild 10.2900 != published 10.3200 (diff -0.03 pp)` |
| `... run` | rc0 · `corr -0.0413 · blend 8.92%/SR 2.053 vs arithmetic 8.88%/SR 1.360 · placebo p=0.0880 · BLEND_GAIN_IS_INCONCLUSIVE`（与修前同判词） |
| 修后 `... --check` | **CHECK OK** rc0 |
| `full_window_check` | cagr_pct=10.32 · published=10.32 · diff_pp=**0.0** · compared_through=2026-12-18 · panel_through=2026-12-25 · panel_cagr_pct=10.29 |

## 未做 / 未验证（如实）

- 链日志里腿 183 仍是 resident red（resume runner 不重跑已跑过的非零腿，r1345；journal 不改）——`s6_chain_resume.py reds` 未逐腿重问（其余 3 条红 leg 探针含 900s 级 checkonly 清扫，本轮不烧）；愈合证据以链腿同一条命令 `--check` rc0 为准。
- 当后续链腿 `etf_nobond_vt` 把发布面刷到 12-25 后，本面 `check()` 的输入移动门（存盘 12-18 vs live 12-25）会先报 STALE rc1，链会付一次 `run` 重算——预期 diff 仍 0（新发布面 10.29 vs 新面板 10.29），本轮未实弹走完这段。
- S6 链切片 l 已发（`results/_s6chain_r2876l.out.txt`，2876 · 16 腿 · 540s，pythonw 分离）；此前 done 191/581（含 4 条 resident red：lane_source_truth rc3 源阻断 / astock_veto_coverage_noise rc3 源阻断 / chain_contract_checkonly_audit rc1 清扫未完 / capital_two_legs_risk rc1 本轮已愈）。
- 工作树遗留脏件（12-08..12-26 数百件）仍未提交，本轮只定向 add 本轮产出。
