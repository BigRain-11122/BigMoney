# QA · S6 链 2876 切片 t：腿 290–303（14 腿，13 rc0 + 1 红已愈 `cut_gate_pass`）（r2892）

- machine: `bm-c` · round 2892 · dept 数据/工程
- transcript：`results/_s6chain_r2892s.out.txt` · journal `results/_s6chain_progress.bm-c.jsonl`
- 链状态：轮前 `done=281 rc0 + 8 red = 289/581`（余 292）→ 轮后 `done=294 rc0 + 9 red = 303/581`（余 **278 腿**）
- 本片：14 腿 / 259s / 13 rc0 / 1 非零（`cut_gate_pass` rc=1 → 本轮内愈）

## 腿 290–303

| 腿 | 耗时 | rc | 读数 |
|---|---:|---:|---|
| 290 `page_repeat_guard` | 0.1s | 0 | 4 face(s) scanned, 0 repeated sentence(s) |
| 291 `etf_book_beta_menu` | 41.0s | 0 | CHECK OK (ticket on 2026-12-25)；`MENU-2026-12-25.json` 新面 |
| 292 `etf_book_beta_estimator_hitrate` | 1.1s | 0 | `EXPANDING_CLOSEST_ON_LOW_POWER` cutoff=2026-12-04 |
| 293 `etf_book_beta_reachability` | 1.1s | 0 | 4 tiers, H=250, 34 points, eff=2.72 |
| 294 `etf_book_beta_holding_ruler` | 1.0s | 0 | `RULERS_DISAGREE` windows=4 basis=ledger_panel_repair_flips |
| 295 `etf_book_width_null_production` | 62.8s | 0 | 写 `results/etf_book_width_null_production.json/.md` |
| 296 `etf_book_width_positive_control` | 68.3s | 0 | 写 `results/etf_book_width_positive_control.json/.md` |
| 297 `etf_paper_signal` | 38.1s | 0 | sleeve 1 next_due None est None pos 5319 anchor pos n 5；`results/etf_paper/ledger.jsonl` 追加 |
| 298 `etf_book_size_rulers` | 0.1s | 0 | 7 field(s) re-derived, 0 mismatch |
| 299 `rebalance_permission_write` | 0.1s | 0 | 写 `results/etf_book_rebalance_permission.json` |
| 300 `rebalance_permission` | 0.1s | 0 | 6/6 OK |
| 301 `cut_gate_pass_write` | 40.6s | 0 | 写 `results/etf_book_cut_gate_pass/CUT-GATE-PASS.json` |
| 302 `cut_gate_pass` | 1.1s | **1** | **14/15 PASS** → 见下 |
| 303 `cut_order_gap_write` | 3.1s | 0 | 写 `results/etf_book_cut_order_gap.json` |

## 红腿 `cut_gate_pass` rc=1 · 根因与修复

**失败行**：`FAIL the implementable arm still sizes at the ticket's k: the cut's own decision date (2026-12-09) is ahead, so nothing has been capped yet`

**根因（判据停在旧相位）**：这道 check 写于 11-12（决策日 2026-12-09 还在未来），断言「可实施臂 `permission_cap_from_decision_date`
的 last k == 未切臂（0.460979）且 > cap（0.402137）」。现在面板已到 **2026-12-25**（决策日已过），
`cut_from()` 从 12-09 起把 k 夹在 cap 上 → 该臂 last k = **0.402137 = cap = min(ticket, cap)**。
这是规则在生效，不是面错：面读数 `CUT_CHANGES_NO_VERDICT`（ADMIT→ADMIT，top-2 −2.56pp，CAGR 7.08→6.52）与 flags 全部成立。

**修复**（`scripts/etf_book_cut_gate_pass.py`）：
- 新增 `implementable_arm_reads(after_last, uncut_last, cap, window_last, decision_date)` 两相位判据：
  窗口末 bar < 决策日 → 原断言（未切、高于 cap）；窗口 ≥ 决策日 → `last k == min(ticket, cap)`（容差 1e-6，k 在面里舍入到 6dp）。
- `check()` 改调该函数（原硬编码单相位断言删除）。
- selftest 20 → **23 腿**：前相位读 ticket 的 k、后相位读 min(ticket, cap)、决策日后仍读未切值仍判红（错例钉死）。

**验证（本轮实跑）**：
- `python scripts/etf_book_cut_gate_pass.py selftest` → **23/23 PASS** rc=0
- `python scripts/etf_book_cut_gate_pass.py --check` → **15/15 PASS** rc=0（原 14/15 rc=1）
- 面本身未改（`asof 2026-12-27T13:39:45+0800`，`evidence_cutoff 2026-12-25`）。

**未验证（如实）**：链 journal 仍记 leg 302 rc=1（红腿不重跑，r1345）；本轮以直跑 `--check` rc=0 为愈合证据，未跑 `s6_chain_resume.py reds` 全量重问 9 条红腿。
