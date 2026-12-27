# QA · S6 链 2876 切片 p：腿 237–245（8 绿 + atlas_family rc2 PARTIAL）（r2890）

- machine: `bm-c` · round 2890 · dept 数据/工程
- 切片产物：`results/_s6chain_r2890p.out.txt`（pythonw 分离，`results/_s6chain_progress.bm-c.jsonl` 追加 6 条 leg_done：240–245）
- 链状态：本轮前 `done=232 rc0 + 4 resident red = 236/581`（余 345）→ 本轮后 `done=240 rc0 + 5 resident red = 245/581`（余 **336 腿**，pending 336）

## 本轮过程披露（腿 237–239 的来源）

轮初一条零参查询（`--max-legs=0 --budget-sec=0` 在工具侧被路由为后台子任务）按「0=无上限」语义跑完了腿 237–239（12:02–12:07，pid 2912）后被停止；随后按规范改用 pythonw 分离器点火切片 p，从腿 240 起（预算 540s · 最多 16 腿）。腿 237–239 的 journal 行合法（各 rc0），一并计入本轮。

## 实跑（3 腿补录 + 切片 p 6 腿 · 切片 949s）

| 腿 | 脚本 | 耗时 | 读数 |
|---|---|---|---|
| 237 | `etf_book_fill_venue` | 1.2s | `CHECK OK`：`INFORMATION_DOMINATES`（gap +1.14pp、recovered −0.03pp、share −0.0263、budget NONE；cutoff 2026-10-30 未变，check-only） |
| 238 | `etf_book_vol_window_phase` | 143.0s | `OK`：`ADOPT_WINDOW` best 30d（4/4 phases earned、4/4 OOS not worse；paired `MIXED_ACROSS_PHASES`；`published_window_stays=true`）+ refresh 67.9s → cutoff 2026-12-25 |
| 239 | `etf_book_vol_window_edge` | 157.0s | `OK`：`EDGE_AT_FLOOR`（网格下探到 5d 不再变好：5/10/15 全 0/4；20d/25d/30d 4/4；paired 仍 MIXED；`published_window_stays=true`）+ refresh 79.8s → cutoff 2026-12-25 |
| 240 | `etf_book_nav_envelope` | 47.2s | `OK`：`2000 resample rows re-judged, every percentile and share matches` + refresh 45.0s → cutoff 2026-12-25 |
| 241 | `etf_book_tail_dependence` | 50.5s | `OK`：`ROBUST_TO_TAILS`（top-10 bars 只占上行 6.18%；drop5 后 CAGR 6.93%、drop10 后 5.30%；top share 复现）+ refresh 47.8s → cutoff 2026-12-25 |
| 242 | `etf_book_block_length` | 22.9s | `OK`：8 block arms 复判（1, 5, 10, 20, 40, 60, 120, 250）+ refresh 20.6s |
| 243 | `etf_book_voltarget_tail` | 1.2s | `OK`：5 paired block arms 复判 |
| 244 | `etf_book_quantile_floor` | 13.9s | `OK`：8 arms、52 pairs 从行重推（每分位、区间、排列 p、判词全匹配） |
| 245 | `etf_book_atlas_family` | 813.7s | **`rc=2` PARTIAL**：7/11 臂面不在世界 `5b1f09d324cdaa32`（bar 2026-12-25）——详见下节 |

## 红腿：`etf_book_atlas_family` rc=2（预算耗尽 · 可续跑）

- check 读数：`stale: 7 of 11 arm faces are not on world 5b1f09d324cdaa32 (bar 2026-12-25) -- buffer_k20@2026-12-11/behind, buffer_k40@…, cost0@…, cost05@…, cost20@…, cost40@…, buffer_k05_cost20@…`
- refresh 实况（`results/etf_book_atlas_arms_rebuild.json`）：`status=PARTIAL` · `verdict=SPLIT_WORLDS` · rebuilt `buffer_k02, buffer_k05, buffer_k10`（3 臂）· left 7 臂 · elapsed 813.3s · audit_publish_rc=0 · audit_check_rc=2
- 根因＝腿内 `refresh --budget=1100` 的预算（余 800s 给臂、300s 留审计）只够 3 臂；不是面坏
- **当轮补救（分离在飞）**：`pythonw _r2890bmc_atlas_detach.py` → 子进程 `scripts/etf_book_atlas_arms_rebuild.py refresh --budget=2400 --workers=8`（launcher pid 27376 / child pid 6324，transcript `results/_r2890_atlas_refresh.out.txt`，首臂 buffer_k20 已起跑）——预计 ~20–30min 收完余 7 臂 + audit publish/check

## 本轮落地面（链自动重写 · cutoff 2026-12-25）

- `results/etf_book_vol_window_phase.json` + `research/ETF_BOOK_VOL_WINDOW_PHASE.md`
- `results/etf_book_vol_window_edge.json` + `research/ETF_BOOK_VOL_WINDOW_EDGE.md`
- `results/etf_book_tail_dependence.json` + `research/ETF_BOOK_TAIL_DEPENDENCE.md`
- `results/etf_book_phase_atlas_buffer_k02.json` / `buffer_k05` / `buffer_k10` + 对应 research md（atlas 3 臂）
- `results/etf_book_phase_atlas_arms.json` + `research/ETF_BOOK_PHASE_ATLAS_ARMS.md`、`results/etf_book_atlas_arms_rebuild.json`
- `results/etf_book_bootstrap/*`（ENVELOPE b1..b250、SHARD、BLOCKS、NOISE）、`results/etf_book_series/NAV-2026-12-25.json` + `latest.json`

## 守卫与证据（本轮实跑）

- S0：`fleet/machine.json` → `bm-c`；HEAD `307c466d6f`（r2889 delivery）== origin/main（fetch 0/0）；`Tools/orphan_face_probe.py` → orphans=0（py_faces=4, resident_servers=2）；`Tools/repo_write_contention.py --lookback-min 45` → rc0 CLEAN（单宿主 pid 15592）。
- S0.5：orders 119 件 / ack 380 / unacked=0；集团 `subsidiaries/cph4/docs/decisions.md` 256527B sha16 `1915b1bb5e78460c`、`orders.md` 132944B sha16 `c6db87dd324b78d9` 与自持水位一致 → 零新决策/令；inbox 无本机未读。
- S1：`Tools/smoke_reuse_probe.py` → `SMOKE_FINISHED` 965/965（2026-12-13T14:09:13），采信未重跑。
- S3/S6：`Tools/saturation_engine.py status` → rc0 idle；`scripts/attrition_ledger_guard.py scan` → CLEAN（4 ledgers，历史 shrink healed）；`scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT（751 entries, streak 51）；`scripts/compute_audit.py` → rc0 FLAG:pool_starvation,supply_floor（calendar·已有）；`scripts/py_watermark.py probe` → rc0 py_low_board_clear；`Tools/idle_trigger.py --worked` → idle_rounds=0。钩子 pre-commit / pre-push 与 `Tools/git-hooks` 源 CR 归一后逐位 MATCH。
- 未动计划任务；零 GPU、零云端。

## 未做 / 未验证（如实）

- 链 2876 余 **336 腿**（246..581）未跑（下一轮点火）。
- `etf_book_atlas_family` 仍记 resident red（journal 只记录本轮首跑 rc2；r1345 不重跑已非零腿）——余 7 臂由当轮分离的 refresh 收尾，下一轮核 `--check-world` 是否 `CHECK OK`。
- 其余 4 条 resident red 原样保留：`lane_source_truth` rc3、`astock_veto_coverage_noise` rc3、`chain_contract_checkonly_audit` rc1、`capital_two_legs_risk` rc1（盘上已愈，journal 不改）。
- 工作树遗留脏件（12-08..12-27，非本轮）未提交，本轮只定向 add。
