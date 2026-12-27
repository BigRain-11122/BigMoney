# QA · S6 链 2876 切片 n：腿 224–234 十一腿全绿（r2888）

- machine: `bm-c` · round 2888 · dept 数据/工程
- 切片产物：`results/_s6chain_r2888n.out.txt`（pythonw 分离，`results/_s6chain_progress.bm-c.jsonl` 追加 11 条 leg_done）
- 链状态：切片前 `done=223/581`（219 rc0 + 4 resident red）→ 切片后 `done=234/581`（230 rc0 + 4 resident red）；余 **347 腿**，估 ~35 片（480s/片）

## 切片实跑（11/11 rc0 · 684s）

| 腿 | 脚本 | 耗时 | 读数 |
|---|---|---|---|
| 224 | `etf_book_capacity_rule` | 68.0s | 写面；cutoff 2026-12-25 |
| 225 | `etf_book_capacity_floor_gap` | 0.1s | `FLOOR_BEYOND_PRICED_ENVELOPE`：地板 20,000,000 vs best 13,794,151（69.0%） |
| 226 | `futures_sleeve_economics` | 3.1s | FRESH face=panel=2026-12-25（check +refresh rc0） |
| 227 | `capital_placement` | 0.1s | 写 `results/capital_placement.json` + `research/CAPITAL_PLACEMENT.md`（cutoff 2026-12-25） |
| 228 | `etf_book_cagr_reconcile` | 121.5s | reconcile OK：card=9.54% ticket=13.01% total=3.47pp interaction=-1.23pp |
| 229 | `etf_book_hysteresis` | 49.2s | 面 OK：cutoff 2026-12-25，grid [0.0, 0.05, 0.1, 0.2, 0.35, 0.5] |
| 230 | `etf_book_buffer_adoption` | 130.1s | 面 OK：`COST_KNOB_ONLY`，60 cells，cutoff 2026-12-25 |
| 231 | `etf_book_hysteresis_paths` | 1.1s | `CHECK OK`：4 arms，100 cells，family=`MIXED_NO_SURVIVOR` |
| 232 | `etf_book_buffer_price_of_size` | 1.1s | `CHECK OK`：4 arms，80 cells，cost_ref=20.26bp at 10M |
| 233 | `etf_book_sleeve_gate` | 161.1s | check OK（0 problems），verdict `NO_GATE` |
| 234 | `etf_book_sleeve_paths` | 148.1s | check ok：15 paths，`NO_GATE` 从行复现 |

## 本轮落地面（链自动重写）

- 已跟踪面（M）：`results/etf_book_capacity_rule.json`、`results/etf_book_capacity_floor_gap.json`、`results/futures_sleeve_economics.json`、`results/capital_placement.json`、`research/CAPITAL_PLACEMENT.md`、`results/etf_book_cagr_reconcile.json`、`results/etf_book_hysteresis.json/.md`、`results/etf_book_buffer_adoption.json`、`research/ETF_BOOK_BUFFER_ADOPTION.md`、`results/etf_book_sleeve_gate.json`、`research/ETF_BOOK_SLEEVE_GATE.md`、`results/etf_book_sleeve_paths.json`、`research/ETF_BOOK_SLEEVE_PATHS.md`

## 守卫与证据（本轮实跑）

- S0：`fleet/machine.json` → `bm-c`；HEAD `640c755cc3` vs origin `0/0`；`Tools/orphan_face_probe.py` → orphans=0（py_faces=5, resident_servers=0）；`Tools/repo_write_contention.py --lookback-min 45` → rc0 CLEAN（单宿主）。
- S0.5：orders 120 件 / ack 275 / unacked=0；集团 `subsidiaries/cph4/docs/decisions.md` sha16 `1915b1bb5e78460c`、`orders.md` sha16 `c6db87dd324b78d9` 与自持水位一致 → 零新决策/令。
- S1：`Tools/smoke_reuse_probe.py` → `SMOKE_FINISHED` 965/965（2026-12-13T14:09:13），未重跑。
- S3/S6：`Tools/saturation_engine.py status` → idle；`scripts/attrition_ledger_guard.py scan` → CLEAN（4 ledgers，历史 shrink healed）；`scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT（751 entries, streak 51）；`scripts/compute_audit.py` → FLAG:pool_starvation,supply_floor（calendar·已有缺口）；`scripts/py_watermark.py probe` → py_low_board_clear；`Tools/idle_trigger.py --worked` → idle_rounds=0。
- 未动计划任务；零 GPU、零云端。

## 未做 / 未验证（如实）

- 4 条 resident red 原样保留（不重跑已非零腿，r1345）：`lane_source_truth` rc3、`astock_veto_coverage_noise` rc3、`chain_contract_checkonly_audit` rc1、`capital_two_legs_risk` rc1（盘上已愈，journal 不改）。
- 链 2876 余 **347 腿**（235..581）未跑；本片只跑到腿 234（预算 540s 被腿 233 跨过，腿 234 为片尾补跑）。
- 未续跑 `chain_contract_checkonly_audit` 清扫；未逐条重问 resident red。
- 工作树遗留脏件（12-08..12-26 数百件）未提交，本轮只定向 add 本轮产物。
