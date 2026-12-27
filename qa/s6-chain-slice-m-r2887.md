# QA · S6 链 2876 切片 m：腿 208–223 十六腿全绿（r2887）

- machine: `bm-c` · round 2887 · dept 数据/工程
- 切片产物：`results/_s6chain_r2887m.out.txt`（pythonw 分离，`results/_s6chain_progress.bm-c.jsonl` 追加 16 条 leg_done）
- 链状态：切片前 `done=207/581`（203 rc0 + 4 resident red）→ 切片后 `done=223/581`（219 rc0 + 4 resident red）；余 **358 腿**，估 ~33 片（480s/片）

## 切片实跑（16/16 rc0 · 495s）

| 腿 | 脚本 | 耗时 | 读数 |
|---|---|---|---|
| 208 | `etf_book_exec_delta` | 0.1s | 写面；`SHEET_IMPLIES_A_SWAP` |
| 209 | `etf_book_exec_delta_check` | 0.1s | `CHECK_OK` rows=9 · turnover=794,020.40 |
| 210 | `etf_book_live_net_track` | 3.8s | `TOO_SHORT_TO_JUDGE`（35 spans · -0.063% gross → -0.018% net @10bp/side，不年化） |
| 211 | `etf_book_order_card` | 2.7s | 写 `ORDER-2026-12-25-card.md` 等 3 件 |
| 212 | `etf_book_fill_window_price` | 61.8s | `THREE_DAYS_IS_THE_KNEE`（两资本档，cutoff 2026-12-25） |
| 213 | `etf_book_fill_window_beta` | 56.7s | `KNEE_SURVIVES_BETA_NEUTRAL_ON_A_PLATEAU` |
| 214 | `entry_price_write` | 3.3s | `ENTRY_PRICE_IS_THE_COMMISSION_FLOOR`（8 档） |
| 215 | `etf_book_size_rulers_write` | 43.4s | 写面；`SIZE_IS_A_RULER_CHOICE` |
| 216 | `etf_book_restatement_shadow` | 1.2s | 写 `restatement_shadow.json` |
| 217 | `etf_premium` | 0.8s | 非交易日 no-op（2026-12-27） |
| 218 | `etf_premium_universe_audit_write` | 1.3s | 写面；`UNIVERSE_SHRANK_WITHOUT_TRADING`（cutoff 12-18） |
| 219 | `etf_book_flip_contamination` | 55.7s | `MATERIAL`：169 个 flip 印使全史年化 +1.13pp、回撤 +1.18pp、Sharpe +0.278；最坏日 -4.68%→修复价 -2.87% |
| 220 | `etf_book_shock_day` | 38.4s | `BETA_MATCHED`：全史 beta 0.12、近 250 bar 0.21（票面 0.20）；20 个最差指数日书 -0.47% vs 指数 -3.87% |
| 221 | `etf_book_card_track` | 39.3s | `GATE rc=0 AGREE` |
| 222 | `etf_book_volgate` | 134.4s | 写 `VOLGATE-2026-12-25.json`；`REFUSE_AS_OVERLAY` |
| 223 | `etf_book_width_audit` | 52.2s | 写 `results/etf_book_width_audit.json` |

## 本轮落地面（链自动重写）

- 已跟踪面（M）：`results/etf_book_exec_delta.json/.md`、`etf_book_live_net_track.json`、`etf_book_fill_window_price.json`、`etf_book_fill_window_beta.json`、`etf_book_entry_price.json/.md`、`etf_book_size_rulers_decision.json`、`etf_book_order/restatement_shadow.json`、`etf_premium_universe_audit.json`、`etf_book_flip_contamination.json`、`etf_book_shock_day.json`、`etf_book_card_track.json`、`etf_book_volgate/latest.json`
- 新增面（??）：`results/etf_book_order/LOTCURVE-2026-12-25-card.json`、`TICKET-2026-12-25-card.json`、`ORDER-2026-12-25-card.md`、`results/etf_book_volgate/VOLGATE-2026-12-25.json`

## 守卫与证据（本轮实跑）

- S0：`fleet/machine.json` → `bm-c`；HEAD `cae5506eef` vs origin `0/0`；`Tools/orphan_face_probe.py` → orphans=0（py_faces=6, resident_servers=0）；`Tools/repo_write_contention.py --lookback-min 45` → rc0 CLEAN（单宿主）。
- S0.5：`Tools/orders_ack_scan.py` → CLEAN（119 orders / 380 acks / unacked=[]）；集团 `subsidiaries/cph4/docs/decisions.md` sha16 `1915b1bb5e78460c`、`orders.md` sha16 `c6db87dd324b78d9` 与自持水位一致 → 零新决策/令。
- S1：`Tools/smoke_reuse_probe.py` → `SMOKE_FINISHED` 965/965（2026-12-13T14:09:13），未重跑。
- S3/S6：`Tools/saturation_engine.py status` → engine_alive=true, queue_depth=0；`scripts/attrition_ledger_guard.py scan` → CLEAN（4 ledgers，历史 shrink healed）；`scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT（751 entries, streak 51）；`scripts/compute_audit.py` → FLAG:pool_starvation,supply_floor（calendar·已有缺口）；`scripts/py_watermark.py probe` → insufficient_history；`Tools/idle_trigger.py --worked` → idle_rounds=0。
- 未动计划任务（按 2026-10-17 CEO 清理令）；零 GPU、零云端。

## 未做 / 未验证（如实）

- 4 条 resident red 原样保留（不重跑已非零腿，r1345）：`lane_source_truth` rc3（moneyflow 源 DOWN）、`astock_veto_coverage_noise` rc3、`chain_contract_checkonly_audit` rc1（清扫 226/262 未完）、`capital_two_legs_risk` rc1（盘上已愈，journal 不改）。
- 链 2876 余 **358 腿**（224..581）未跑；本片只跑到腿 223。
- 未续跑 `chain_contract_checkonly_audit` 清扫（与链并发会抢共享面）；未逐条重问 resident red。
- 工作树遗留脏件（12-08..12-26 数百件）未提交，本轮只定向 add 本轮产物。
