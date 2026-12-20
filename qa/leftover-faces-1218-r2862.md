# r2862 · 12-11 遗留陈旧面清到 12-18 + 两条「检查不说 STALE，链永远不付刷新」的闸修好

日期：2026-12-20 · 机 bm-c · 部门：工程 / 研究

上游线索：r2861 轮报「未做」栏点名的 7 张 pre-existing 陈旧面（停 12-11 / HEAD 里仍是
12-10）：`vol_window_phase`、`vol_window_edge`、`overnight_gap`、`open_slicing`、
`causal_rebuild`、`next_decision`、`hysteresis`；以及 r2859 停下的全量 S6 链
（133/581 腿，剩 448 腿）。

## 本轮修的两个「check 红但不说 STALE」缺陷（r2475 族）

链的刷新门（`Tools/s6_chain_bmc.py::run_leg`，r1345）只在 check 文本里出现 `stale` 或
`face missing` 时才花刷新。两张面于是永久红：

| 面 | 改前 check 实测 | 根因 | 修法 |
|---|---|---|---|
| `etf_book_next_decision` | rc1 `CHECK_FAIL projection needed_sessions 18 != 13`（1.2s） | 输入面 `etf_book_production` 的 `sheet.as_of_bar` 已 12-11→12-18，而 check 只复算自己的投影，把「输入移动」印成「投影不一致」 | 接 `face_input_gate` 双尺（bar + pin）：声明 `INPUTS`（production/permission/swap_units/ledger/官方日历/两个读日历脚本）、`run()` 写 `inputs_digest = FIG.pins(...)`、`check()` 首行 `FIG.stale_reasons(...)` 非空即 `CHECK STALE` rc3。selftest +4 腿（L30/L30b/L30c/L30d） |
| `etf_book_floor_refresh_cadence` | rc3 `CHECK FAILED: sample.annual_carry_cny 3541.0 != 3531.0` / `frozen_window…2658.0 != 2651.0`（0.2s） | 面孔里的书本年化（`cagr_pp` 10.35，`book_evidence_cutoff` 12-11）随 `etf_nobond_vt` 走到 10.32 / 12-18，而 check 的 stale 列表没有这两项，钱数差被印成 `CHECK FAILED`，链不付刷新 | 把 stale 判定抽成 `input_staleness(face, fresh)`，新增 `book_evidence_cutoff` / `cagr_pp` / `cagr_source` 三项比对；selftest +2 腿（L13/L13b） |

## 七张遗留面重发（S6 链定向腿，全部 cutoff → 2026-12-18）

| 面 | 链腿 rc / 耗时 | 重发后读数（与 HEAD 12-10 相比判词不变） |
|---|---|---|
| `etf_book_causal_rebuild` | rc0 81.4s | `IRRECOVERABLE`（best_arm smooth_k2 +0.28pp 不可采） |
| `etf_book_hysteresis` | rc0 48.0s | 面重导（cutoff 12-18） |
| `etf_book_vol_window_phase` | rc0 143.3s | `ADOPT_WINDOW` best_window 30、4/4 phase |
| `etf_book_overnight_gap` | rc0 75.7s | `NO_GAP_EDGE`（entry_bars 85，mean_abs_gap_bp 41.95→41.96） |
| `etf_book_open_slicing` | rc0 82.6s | `NO_SLICING_EDGE` |
| `etf_book_vol_window_edge` | rc0 156.2s | `EDGE_AT_FLOOR`（best 20d vs shipped 60；paired MIXED_ACROSS_PHASES）+refresh 80.5s |
| `etf_book_next_decision` | 修闸后链腿 rc0 3.5s（refresh 1.2s） | `UNKNOWN`；`projection.covered_sessions` 15→9、`needed_sessions` 18→13，cutoff 12-18，带 `inputs_digest` |

## 额外发现并清掉的两张陈旧面

* `etf_book_buffer_adoption`（链腿 rc0 130.8s）：改前 rc2
  `face is stale: priced on 2026-12-11 while the production card is on 2026-12-18`
  + 控制臂 `0.095400 → 0.094900`；重发后 cutoff 12-18、verdict `COST_KNOB_ONLY`（60 cells）。
* `etf_book_floor_refresh_cadence`（修闸后链腿 rc0 0.5s，refresh 0.2s）：`STALE:
  book_evidence_cutoff 2026-12-11 -> 2026-12-18` / `STALE: cagr_pp 10.35 -> 10.32`
  → 重发 `CHECK_OK GAP_IS_A_FORWARD_LABEL grid=20/20 relabel=1 frozen=18/2.5685pp`。

## 验证

* `etf_book_next_decision.py selftest` **33/33 PASS**；改后、重发前 `check` 实测
  `CHECK STALE: STALE face cutoff 2026-12-11 is older than the panel's last bar 2026-12-18;
  NO_INPUT_FINGERPRINT…` **rc3**。
* `etf_book_floor_refresh_cadence.py selftest` **25/25 PASS**；改后、重发前 `check` 实测
  `STALE: book_evidence_cutoff 2026-12-11 -> 2026-12-18` **rc3**。
* S6 链实测：`next_decision` 腿 `CHECK_OK verdict=UNKNOWN next=None claims=3 off_grid=0
  +refresh(rc=0,1.2s)` rc0；`floor_refresh_cadence` 腿 `CHECK_OK GAP_IS_A_FORWARD_LABEL
  grid=20/20 relabel=1 frozen=18/2.5685pp +refresh(rc=0,0.2s)` rc0。
* 九张重发面 JSON `evidence_cutoff` 全 = 2026-12-18（floor_refresh 面自身 cutoff
  仍是票面样本 12-11，书尺 cutoff 已 12-18）；各腿 journal rc 全 0。
* 相邻消费者顺带复核：`execution_exhaustion` check rc0、`k_grid --check` rc0、
  `phase_atlas --check` rc0、`phase_k_curve --check` rc3 STALE（12-04，链外）、
  `phase_pairing --check` rc3 STALE（12-04，链外）。
* 全量链续跑：`pythonw Tools/run_chain_detached.py results/_s6chain_r2862.out.txt 2859 60 600`
  从 r2859 的 133/581 续起（注：必须传原起跑轮 2859，传 2862 会被
  `refusing: no full-chain chain_start for round 2862` 拒掉）；已补到 139/581 以上（在飞）。

## 自捕

* 第一次用 `--only=` 在工具前台跑 5 腿，超过 5 分钟无输出被工具取消（`python` 输出被
  `Select-Object -Last` 缓冲）——已完 3 腿落盘（journal 可见），余下 4 腿改
  `Start-Process pythonw` 分离跑完。前台直跑链腿要落 `.out.txt` 或分离。
* `run_chain_detached.py` 的轮号参数是「链真正起跑的轮」不是当前轮；传错即 rc3 秒退。
* `floor_refresh_cadence` 的 check 自己把 `book_evidence_cutoff`/`cagr_pp` 移动归类成
  钱数差——同 r2475「不说 STALE 的红」。修后仍保留原 mismatch 逐项比对，只在输入动时
  才先报 STALE。

## 未做（如实）

* 全量 S6 链仍未跑完（r2859 起的 581 腿只到 ~140；本轮续跑在飞，预算 600s）。
* `phase_k_curve` / `phase_pairing`（停 12-04，不在链腿里）未重发，留后续轮。
* 全量冒烟未重跑（沿用 12-13 14:09:13 的 965/965）。
