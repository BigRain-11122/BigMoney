# QA · floor_toll 控制臂拿今天的 k 比旧回执的 k（r2882）

- machine: `bm-c` · round 2882 · dept 数据/工程
- files: `scripts/etf_book_floor_toll.py`（selftest 21/21）· `results/etf_book_floor_toll/FLOOR-TOLL.json` · `qa/floor-toll-control-window-r2882.md`
- 上游：check-only 清扫 2026-12-26T22:00 结果 `results/chain_contract_checkonly_audit.json`（216/262 probed，INCOMPLETE_SWEEP，10 red）

## 红项

`floor_toll`：`UNEXPLAINED_RED` rc1 → `[check] CONTROL NOT OK: gap=0.000649`。
当时盘上面（asof 21:36）：控制臂 `ticket_k_no_cut.k_last=0.460979`，而它要复现的
`results/etf_book_cut_gate_pass/CUT-GATE-PASS.json` 写 `last=0.46033`。

## 根因（同一把尺子）

CUT-GATE-PASS 是 2026-12-18 面板上的回执（`window.last=2026-12-18`，1560 bars）。
floor_toll 现在跑在 2026-12-25 面板（1565 bars）。多出来的 5 根 bar 让
`k_schedule` 在 2026-12-21 多出一个调仓决策，把「今天的 k_last」推到 0.460979；
但回执窗口内最后一根 bar 的实际 k 仍是 `0.4603304639760892 → 0.46033`。
原控制臂拿 live 最后一行去比旧回执，把窗口外一次新决策读成控制失败。

实测：

| 日期 | 控制臂 k |
|---|---|
| 2026-12-18（回执窗口末） | 0.460330（6dp → 0.46033，与回执一致） |
| 2026-12-25（今日末） | 0.460979 |

## 修法

`scripts/etf_book_floor_toll.py`：

- `published_uncut_k()` 同时读回执的 `window.last`；
- 新 `control_at_cutoff(k_series, published)`：在 `k_series.loc[:window_last]` 的最后一条上
  取 k 与回执比对（不是 live 最后一条）；无日期/无窗口 → fail-closed；
- face 的 `control` 块记 `compared_on`、`k_last`（回执窗口上）、`published_k_last`、
  `k_last_live`、`live_last_date`、`gap`、`ok`；
- `check()` 现在从面内字段重新推导 `gap` 和 `ok`，与发布值不符即红；
- selftest 增 R/S/T 三腿（窗口内比对 / 窗口内真的移动仍红 / 无窗口日期 fail-closed）→ **21/21 PASS**。

## 验证（实测）

- `python scripts\etf_book_floor_toll.py selftest` → `selftest: 21/21 PASS` rc0
- `python scripts\etf_book_floor_toll.py run` → rc0：
  - `verdict=CONTINUOUS_EQUALS_DECISIONS`
  - `control_ok=true`, `control_gap=0.0`, `compared_on=2026-12-18`
  - `max_abs_dk_between_rules=0.0`、`max_nav_gap_between_rules=0.0`、`toll_pp_per_yr=0.0`
  - `price_of_obedience_pp_per_yr=0.56`（uncut CAGR 7.08% vs 截断 6.52%）
  - `uncut_overage`: 525/1565 bars，`max_overage=0.076686`；窗口 2020-07-16..2026-12-25（1565 bars）
  - `pending_decisions_after_receipt=1`
- `python scripts\etf_book_floor_toll.py check` → `CHECK_OK verdict=CONTINUOUS_EQUALS_DECISIONS |dk|=0.0` rc0

## 未验证（如实）

- 未重跑完整 900s check-only 清扫去更新 `chain_contract_checkonly_audit.json`；本轮只修
  这一条红并用其自身 check 复验。清扫按 `script_digest` 缓存，下一次清扫会因本脚本
  sha 变化自动重探 `floor_toll`。
- 其余 9 条红未动。
- 控制臂比较的是回执 `window.last` 那根 bar 的在册 k；回执本身未重新生成。
