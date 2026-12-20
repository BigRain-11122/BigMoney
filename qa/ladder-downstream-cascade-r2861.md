# r2861 · capacity_ladder 重导之后的梯子下游级联重发（含 production 刷新）

日期：2026-12-20 · 机 bm-c · 部门：工程 / 研究

上游线索：`qa/capacity-ladder-pin-r2861.md`（`scripts/etf_book_capacity_ladder.py` 接上
`face_input_gate` 的 bar + pin 双尺，`results/etf_book_capacity_ladder.json` 在 12-18 面板
重导，`ladder_year_axis` 合 join）。重导改变 ladder 的 pin（sha16），读它的下游面全部
判旧。

## 触发的下游与重发结果

按依赖序逐张 `run` → `check`（全部 cutoff 2026-12-18）：

| 面 | 重发前 check | 重发 | 重发后 check / 读数 |
|---|---|---|---|
| `etf_book_ladder_ticket_impact` | rc1 `CHECK FAILED: ladder moved (STALE)` | 62.6s | rc0 `rung=1 ceiling=6,470,890 K_DEPENDENT deltas={k_5:-0.2,k_10:-0.4,k_20:-0.8}`；cutoff 12-10→12-18 |
| `etf_book_ladder_r6_entry_ticket` | rc1 `ladder moved (STALE); cutoff vs ladder` | 38.1s | rc0 rung 6 ceiling **22,944,115→16,044,667**，k10_bp 19.9828，`R6_ENTRY_IS_A_MONTH / SUBLINEAR` |
| `etf_book_ladder_r6_holding_toll` | rc1 同上 | 43.4s | rc0 rung6 ceiling 16,044,667，k10_delta **-1.35pp**，ratio 8.5→**7.635**，`K_DEPENDENT` |
| `etf_book_card12_capacity_toll` | rc3 `STALE: production moved since the face was cut` | 48.4s（见下） | rc0 `FLOOR_BEYOND_THE_CARDS_OWN_RULER` cap_min 6,944,444 / toll_k5 -0.77 |
| `etf_book_width_impact_toll` | rc1 `wide frontier moved; ceiling moved; ladder toll moved; rung-3 ticket moved; cutoff vs ladder` | 51.2s | rc0 `cell=N35_R20 ceiling=20,812,233 k10_delta=-1.17pp entry_bp=18.5732 K_DEPENDENT`；flat 12.89→12.76% |
| `capital_two_legs` | rc2 `STALE: inputs moved: etf_rate_pct 10.35 -> 10.32`（r2860 nobond_vt 债务） | 1.5s | rc0 `face agrees with both quoted faces (cutoff 2026-12-18)` |
| `etf_book_ladder_benchmark_ruler` | 自己 check rc0，但数据停在 12-09（target_rung 6/22.9M） | 59.9s + render | rc0 判词翻为 **`LADDER_NEVER_REACHES_THE_FLOOR`**（target_rung=None），MD 同步 |

## production 刷新（card12 join 的根因）

`etf_book_card12_capacity_toll` 首跑 12-18 时判 `CARD_BOOK_NOT_REPRODUCED`：卡书平成本重推
0.0949 / 0.981 / 0.932 vs `results/etf_book_production/latest.json`（cutoff **2026-12-11**）
0.0954 / 0.984 / 0.932。根因是生产面停在 12-11（12-13 之后 12-18 面板已推进）。

* `python scripts/etf_book_production.py` → rc0（60s 级）：
  `PRODUCTION-2026-12-18.json` 新增，`latest.json`/`CARD.md` 更新；
  n12_vt08 **0.0949 / 0.981 / 0.932**，cutoff 12-18。
* 重跑 `etf_book_card12_capacity_toll.py run` → join_card 恢复 ok=true，
  判词回到 `FLOOR_BEYOND_THE_CARDS_OWN_RULER`，check rc0。

## 扫面验证

* 23 张 `face_input_gate` 面全扫 `check`：全部 rc0（其中 7 张用 `--check` 旗标，其中
  `run --check` 6 张、`--check` 1 张；`etf_book_brake_sensitivity` 62.9s，其余 ~1s）。
* S6 链定向五腿（`--round 2861 --only=etf_book_ladder_ticket_impact, etf_book_ladder_r6_entry_ticket,
  etf_book_ladder_r6_holding_toll, card12_capacity_toll, capital_two_legs`）全 rc0。
* 邻近面无回归：`capacity_worst_day` `--check` rc0、`closed_axes` `--check` rc0、
  `held_leg_forward_watch` rc0、`ladder_benchmark_ruler` rc0、`size_rulers_decision --check` rc0。

## 自捕

* 扫面用裸词 `check` 调 `closed_axes` / `capacity_worst_day` 时，两脚本只认 `--check`，裸词
  掉进默认 `run()`（r2782 族）——只是把 `generated` 戳重写（数值零变化）。已
  `git checkout` 回滚，换 `--check` 复验 rc0（两者都「check 自己不改字节」）。
* `capacity_ladder` 重导后值没变（只多 `inputs_digest`/耗时），但 pin 变了 → 下游面仍必须
  重发（r1311 族：pin 的变化本身就是 STALE）。

## 未做（如实）

* 全量 S6 链（580+ 腿）未跑；全量冒烟未重跑（沿用 12-13 14:09:13 的 965/965）。
* 12-18 面板推进后仍停在 12-11 的面（历史欠账，非本轮引入）未动：
  `vol_window_phase`/`vol_window_edge`（rc2 panel moved）、`overnight_gap`/`open_slicing`/
  `causal_rebuild`（rc3 cutoff 12-11）、`next_decision`（rc1 projection）、`hysteresis`（rc2
  cutoff 12-11）——待完整 S6 链或后续轮清。
