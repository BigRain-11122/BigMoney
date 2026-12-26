# QA · S6 链 2876 切片 148–165 收口 + floor_toll 复扫转 CURRENT（r2883）

- machine: `bm-c` · round 2883 · dept 数据/工程
- files: `results/_s6chain_r2876h.out.txt` · `results/_s6chain_r2876i.out.txt` · `results/etf_book_universe_lock.json` · `results/etf_sign_*.json` · `results/etf_lowvol_book.json` · `results/etf_book_production/*` · `results/chain_contract_checkonly_audit.json` · `results/_checkonly_sweep_r2883.out.txt` · `qa/chain-slice-148-165-r2883.md`
- 上游：r2882 启动切片 h（pid 8744）；check-only 清扫 r2870 结果 216/262 probed · 10 red

## 1. S6 链 2876 切片 h（腿 148–159，pid 8744）

`pythonw Tools/run_chain_detached.py results/_s6chain_r2876h.out.txt 2876 16 600`

| 腿 | 名 | rc | 秒 | 读数 |
|---|---|---|---|---|
| 148 | etf_book_universe_lock_write | 0 | 88.3 | REBUILT（face_bar 2026-12-18 / upstream 2026-12-25） |
| 149 | etf_book_universe_lock | 0 | 1.0 | CHECK OK: MIXED_ACROSS_PHASES（delta +0.21pp over 4 phases） |
| 150 | etf_sign_pit | 0 | 71.7 | signs_in_sample |
| 151 | etf_sign_enum | 0 | 58.5 | signs_sit_at_the_sample_optimum |
| 152 | etf_sign_stability | 0 | 62.9 | sign_ordering_does_not_transfer |
| 153 | etf_sign_prior | 0 | 0.4 | peeking_loses_to_the_textbook |
| 154 | etf_sign_cells | 0 | 116.7 | sign_order_partly_stable |
| 155 | etf_lowvol_book | 0 | 35.7 | lowvol_worse |
| 156 | etf_sign_pit_combo | 0 | 114.3 | pit_combo_no_value |
| 157 | etf_book_block_write | 0 | 1.0 | → `results/etf_book_bootstrap/BLOCKS-2026-12-11.json` |
| 158 | etf_book_production | 0 | 48.5 | PRODUCTION-2026-12-25.json / CARD.md / latest.json |
| 159 | etf_book_causal_headline | 0 | 45.2 | 22:25:10 收（slice h 尾巴） |

## 2. 切片 i（腿 160–165，child pid 15744）

`pythonw Tools/run_chain_detached.py results/_s6chain_r2876i.out.txt 2876 24 600`（wrapper 14540 → child 15744，22:25:26 起）

| 腿 | 名 | rc | 秒 | 读数 |
|---|---|---|---|---|
| 160 | etf_book_causal_rebuild | 0 | 103.9 | audits A3/A4/A5=True |
| 161 | etf_book_overnight_gap | 0 | 260.2 | audits A6/A7/A8=True |
| 162 | etf_book_open_slicing | 0 | 99.9 | cutoff 2026-12-25 |
| 163 | etf_book_exit_liquidity | 0 | 51.9 | MIXED_ACROSS_PHASES（share_below_gate mean 0.0423 / drag 0.208 pp/yr） |
| 164 | etf_book_forced_hold | 0 | 57.5 | CENSORED_TAIL_IS_IMMATERIAL（tail 112/4020 priced 112 open_at_end 0；0.0404 pp/yr） |
| 165 | etf_book_min_capital | 0 | 396.5 | 10,000,000 起 · 6.22% · +0.57pp · 0.00% · 169,789 |

收口：`slice: 6 leg(s) in 970s, rc0=6, nonzero=-`，`remaining=416 verdict=IN_FLIGHT`，`EXIT 0`。
**累计 done 165/581**（剩余 416 腿）；下一切片 j 已发（wrapper 26048 → child 3896，22:42:30）。

## 3. check-only 复扫（r2883，budget 900s，22:40:59 收）

`python Tools/run_checkonly_sweep_detached.py results/_checkonly_sweep_r2883.out.txt 900`

- `n_probed` **216 → 226** / 262，`n_red` 10 → 11，`resumed=211`，`INCOMPLETE_SWEEP`（`elapsed_sec=900.2`）。
- **验收物达成**：`floor_toll` 因 r2882 改了脚本 digest 被复探 → **CURRENT**（rc0，`[check] CHECK_OK verdict=CONTINUOUS_EQUALS_DECISIONS |dk|=0.0 price_of_obedience=0.56pp/yr`）。
- 同窗旁证：`floor_toll_write` → CURRENT；`reader_text_audit`（原 UNPROBED_TIMEOUT）→ CURRENT。
- 新探出的红（此前未 probed，非回归）：`year_line_reach_write` rc2 UNEXPLAINED_RED（`[cell] N3_R10_10bp cagr=11.1 top2=0.675561`）；`year_line_reach` rc1 UNEXPLAINED_RED（`Traceback (most recent call last):`）。
- 超时未探：`punctuality_write`（120s）、`vt_ladder`（29s）。
- 其余 9 条旧红未动（update_daily / lane_source_truth / capacity_at_size_write / capacity_at_size / t35_open_fill_verify / face_input_staleness / half_year_provenance_write / concentration_levers_write / concentration_levers）。

## 4. 守卫

- `attrition_ledger_guard scan` **CLEAN**（4 账本；3 处历史缩行 healed）。
- `pool_dualrun_reconcile run` **ZERO-DRIFT**（751 条 · streak 51 · cutoff 2026-12-11T10:45）。
- `compute_audit` rc0 **FLAG:cap_violation**（cpu 97% 超过 cap；链切片 + check-only 清扫两任务并发所致；无 zombie/hog）。
- `py_watermark probe` rc0 **loaded_ok**（cpu 90% · py 100% · 3 样窗均 33.4% · local_batch_running=true）。
- `orphan_face_probe` orphans=0（py_faces 8 · resident_servers 2）。
- `repo_write_contention --lookback-min 45` rc0 **CLEAN**（单 codely 宿主 pid 13468）。
- `smoke_reuse_probe` **SMOKE_FINISHED**（965 腿 / 965 过 / 0 红 @2026-12-13T14:09:13）→ 采信不重跑。

## 5. 未验证（如实）

- 新露出的 `year_line_reach` 红只记录未归因/未修。
- check-only 清扫未扫完（226/262，余 36 腿未探）。
- 切片 j 在飞（腿 166 起），本轮未收。
- 工作树 521 个脏件（12-08..12-26 遗留）未提交。
