# QA · S6 链 2876 切片 q–s：腿 246–289（44 腿，41 rc0 + 3 非零，三条旧红已愈）+ 补抓 2026-12-25 ETF 溢价快照（r2891）

- machine: `bm-c` · round 2891 · dept 数据/工程
- transcript：`results/_s6chain_r2891.out.txt`（腿 246–257）·`results/_s6chain_r2891q.out.txt`（腿 258–261）·`results/_s6chain_r2891r.out.txt`（腿 262–275）·`results/_s6chain_r2891s.out.txt`（腿 276–289）；journal `results/_s6chain_progress.bm-c.jsonl`
- 链状态：轮前 `done=240 rc0 + 5 resident red = 245/581`（余 336）→ 轮后 `done=281 rc0 + 8 resident red = 289/581`（余 **292 腿**）

## 腿 246–289（44 腿）

| 腿 | 脚本 | 耗时 | 读数 |
|---|---|---|---|
| 246–257 | atlas_phase/floor/width/reader/rule/leg_attribution 族 | 358s（12 腿） | 11 rc0 + `etf_book_phase_atlas_arms` rc=1（后已愈，见下） |
| 258–261 | voltarget_lag / voltarget_phase / cost_tape / band_ruler | 681s（4 腿） | 4/4 rc0：cost_tape `CONSERVATIVE \| SURVIVES`；band_ruler `ROWS_NOT_COMPARABLE`（window +4.29pp, universe +0.4） |
| 262–275 | window_label / live_quote / premium_leak_write / label_census / alias_census / harvest_census / alias_stability / capacity_edge / month_concentration / year_boundary / capacity_caveat_drift_audit / capacity_ticket / ticket_band / ticket_floor_write | 262s（14 腿） | 12 rc0 + 2 非零（见下）；window_label `ROW_LABELED_BY_WINDOW`（gap +4.31pp/yr，full 7.50%，2020-2023 3.9%，2024+ 11.81%）；month_concentration `THE_MONEY_IS_SPREAD_OVER_THE_CALENDAR`（top_k_share 0.212）；year_boundary `THE_LINE_READS_THE_CALENDAR`（fail 2/12，calendar 0.7083 vs line 0.70）；capacity_ticket `TRADABLE_IN_EVERY_READ_SESSION`；ticket_band `BOTH_LINES_HOLD_AT_SIGNED`；ticket_floor `TRADABLE_AT_1000000` |
| 276–289 | sell_plan / capital_union_decision / width_fit / width_return / width_neighbors / closed_axes / k_gap / k_rule_gap_series / cohort_age / universe_birth / lane_roster_disk_audit_pre_page / ceo_page / day_delta_write / day_delta | 576s（14 腿） | **14/14 rc0**：width_return `BOTH_CHEAP`（gap 1.4300pp，333.8s）；width_neighbors `SIX_NAMES_SURVIVES_EVERY_CLOCK`；closed_axes `NO_AXIS_REACHES_THE_FLOOR`（axes 4/4）；k_gap rows=5 total=55,264.70；k_rule_gap_series `GAP_IS_CALIBER`；cohort_age `PARTIAL`（mature3_gap −1.13pp，universe 1565）；universe_birth `NO_NEW_PRODUCT_EFFECT \| SPREAD_ACROSS_NAMES`（existed_gap 0.54pp）；ceo_page 写 live_book_section_bars；day_delta `DATA_ADVANCED`（moved=10825, unexplained=0） |

## 三条非零腿 · 根因与修复（均在本轮内愈）

**共同根因**：`data/etf_premium/snap` 最新只到 **2026-12-18**，缺 12-21..12-25 五节。原因=链数天停在腿 240 附近，腿 217 `etf_premium`（`etf_premium_face.py fetch`）只是 12-27 11:07 才再次轮到——而 gate 只在交易日放行（周日 → `not a trading session` no-op），`--force` 只是手跑口。三处后果：

1. `etf_book_premium_leak_write` rc=3 `NO_IOPV_SNAPSHOT` —— ticket 在 2026-12-25，快照无该日。
2. `harvest_census` rc=1 `STALE: face bar 2026-12-18 is behind the settled lane bar 2026-12-25` —— 三个上游面（alias_census / label_census / swap_trigger）的 `session` 都从 `gap.board_labels()` 的 `latest_snapshot()` 来，快照停 12-18 则面就停 12-18。
3. `etf_book_phase_atlas_arms` rc=1 "face is inconsistent: 7 field(s) disagree with a re-derivation" —— r2890 的 atlas 余 7 臂 refresh（12:45 收尾）当时还没进面。

**修复动作**：
- `python scripts/etf_premium_face.py fetch --session 2026-12-25` → 东财源 502（5 个域名全拒）→ sina 回退（`sina.nav_not_iopv`，1668 行）→ 写 `data/etf_premium/snap/2026-12-25.csv` + navok，NAV 板 1704 只 → render `results/etf_premium/PREMIUM-2026-12-25.{md,json}`。
- 顺次重跑面：`etf_alias_census run`（session → 2026-12-25，families 36 / pairs 1668 / cost_cny 1,551.9）→ `etf_label_census run`（session 12-25，pairs 388，lying 13，total_cost 19,091.5）→ `etf_book_swap_trigger run`（NOT_ACTIONABLE 1，threshold 0.16pp）→ `etf_swap_harvest_census run` → `etf_book_premium_leak run`。
- atlas：`etf_book_atlas_arms_rebuild.py --check-world` → **CHECK OK: 11 arm faces priced one world 5b1f09d324cdaa32 (bar 2026-12-25, spanning)**（r2890 的 refresh 收尾实测：REBUILT 7 臂，audit_publish_rc=0 audit_check_rc=0，1108.4s）。

**修复后 check（实跑）**：
- `etf_swap_harvest_census.py check` → rc0 `CHECK OK problems=[] rows=856 measured=689`；面判词 `PAYS_BELOW_THE_RULER`（856 候选 / 689 可测 / 198 收得回 / 491 收不回；一手 10 万合计 120,939 元；重排 100 次中位 313 对，p=1.00）。
- `etf_book_premium_leak.py check` → rc0 `CHECK_OK verdict=ENTRY_PREMIUM_SMALL premium=CNY 48.01 (0.01% of the order)`。
- `etf_book_phase_atlas_arms.py --check` → rc0（10 臂判词：buffer_k05 REJECT / cost05 NOT-SEPARABLE / cost20 REJECT / cost40 REJECT / buffer_k10 NOT-SEPARABLE / buffer_k20 NOT-SEPARABLE / buffer_k02 NOT-SEPARABLE / buffer_k40 NOT-SEPARABLE / buffer_k05_cost20 REJECT / cost0 NOT-SEPARABLE）。
- `etf_label_census --check` rc0；`etf_book_swap_trigger check` rc0；`etf_alias_census --check` rc0。

**残留（如实）**：快照洞 12-21..12-24 仍缺——gate 的盘前回抓只补 `prev_close` 一日，且周日/节假日不动；`--session` 补抓走实时盘面，对历史日会 `board reports 2026-12-25, target 2026-12-21` 拒绝。这 4 日的洞是永久记录缺口（与 `board_gap` 自述一致）。

## 本轮落地面（链自动重写 · cutoff 2026-12-25）

- `results/etf_alias_census.{json,md}`、`etf_label_census.{json,md}`、`etf_book_swap_trigger.{json,md}`、`etf_swap_harvest_census.{json,md}`、`etf_book_premium_leak.json`
- `data/etf_premium/snap/2026-12-25.csv` + `.navok.json`、`results/etf_premium/PREMIUM-2026-12-25.{md,json}`
- `results/etf_book_phase_atlas_*.json`（7 臂）+ `research/ETF_BOOK_PHASE_ATLAS*.md` + `results/etf_book_atlas_arms_rebuild.json` + `results/etf_book_atlas_toll_ladder.*`
- `results/etf_book_window_label.json`、`month_concentration`、`year_boundary`、`capacity_caveat_drift_audit`、`capacity_ticket`、`ticket_band`、`ticket_floor`、`width_return`、`width_neighbors`、`closed_axes`、`k_gap`、`k_rule_gap_series`、`cohort_age`、`universe_birth`、`day_delta`、`window_label`、`capacity_edge`、`alias_stability`、`live_book_section_bars` + 对应 `research/*.md`；`docs/live_book/LIVE-BOOK-20261227.*`、`docs/live_book/latest.json`、`results/etf_book_stress/STRESS-20261225.json`

## 守卫与证据（本轮实跑）

- S0：`fleet/machine.json` → `bm-c`；HEAD `e57554a388`（r2890 delivery）== origin/main（fetch 0/0）；`Tools/orphan_face_probe.py` → `{"py_faces":4,"orphans":0,"orphans_cleared":0,"resident_servers":1}`；`Tools/repo_write_contention.py --lookback-min 45` → rc0 CLEAN（单宿主 pid 12112）。
- S0.5：`Tools/orders_ack_scan.py` → CLEAN（119 orders / 380 acks / unacked=[]）；集团 `subsidiaries/cph4/docs/decisions.md` 256,527B sha16 `1915b1bb5e78460c`、`orders.md` 132,944B sha16 `c6db87dd324b78d9` == 自持水位（`last_decisions_sha`/`last_orders_sha`）→ 零新决策/令；inbox 仅 12-19 给 bm-a 的旧信未动。
- S1：`Tools/smoke_reuse_probe.py` → `SMOKE_FINISHED 965 legs / 965 pass / 0 fail (2026-12-13T14:09:13)` → 采信未重跑。
- S3/S6 守门：`Tools/saturation_engine.py status` rc0 idle；`scripts/attrition_ledger_guard.py scan` → CLEAN（4 ledgers，历史 shrink healed）；`scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT（751 entries，streak 51）；`scripts/compute_audit.py` → rc0 `FLAG:pool_starvation,supply_floor`（calendar·已有）；`scripts/py_watermark.py probe` → rc0 `insufficient_history`（n=2，local_batch=true＝切片在飞）。
- 未动计划任务（D-20261215-12 冻结）；零 GPU、零云端。

## 未做 / 未验证（如实）

- 链 2876 余 **292 腿**（290..581）未跑（下一轮点火）。
- 快照洞 12-21..12-24 未补（无法用现行 gate 补历史日）；`etf_premium` 腿下一个交易日盘前会回抓 `prev_close`（12-28 抓 12-25 已在盘）。
- 旧 4 条 resident red 原样保留：`lane_source_truth` rc3、`astock_veto_coverage_noise` rc3、`chain_contract_checkonly_audit` rc1、`capital_two_legs_risk` rc1（盘上已愈，journal 不改 r1345）；本轮新愈的 4 条（atlas_family rc2 / phase_atlas_arms rc1 / premium_leak_write rc3 / harvest_census rc1）在 journal 里仍是 red，面与 check 已绿。
- checkonly 清扫未续；工作树遗留脏件（12-08..12-27）未提交，本轮只定向 add。
- CODELY.md（49,649B）本轮未 append 记忆行：追加会越过 50KB 水位，须另窗热冷整编（本轮不占）。
