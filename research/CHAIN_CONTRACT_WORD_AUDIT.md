# 哪些链腿永远不会自己好

> 生成 2026-12-11T19:28:22+0800 ｜ 链 `Tools\s6_chain_bmc.py` ｜ 553 腿 / 294 条带写者的腿

## 一句话

链只在探针自己印出 **STALE**（或“face missing”）时才付钱重生一张面（r1934/r1850 判例，这条规矩是对的——放宽它等于用重生把真缺陷抹掉）。于是凡是把「上游动了」写成 “behind / moved / advanced” 而从不写 STALE 的腿，就成了**永久红**：写者永远不会被买，面停在旧 bar 上，只有人手动跑一次才会绿。

读数：**294 条带写者的腿里 29 条不会说那个词，其中今天红着、且无法自愈的 0 条**。判词 **STRUCTURAL_RISK_ONLY**。

## 逐腿

| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |
|---|---|---|---|---|
| etf_book_bond_bear_stress | `scripts/etf_book_bond_bear_stress.py` | CURRENT | （一个都没有） | check ok: 4 arms, base 8.95% -> flat 7.72%, gate 0.0 |
| etf_book_capacity_at_question | `scripts/etf_book_capacity_at_question.py` | CURRENT | （一个都没有） | CHECK OK verdict=PARTICIPATION_CAP_BINDS_FIRST required_cap=1.6112% headroom=40.5x |
| etf_book_capacity_partial_fill | `scripts/etf_book_capacity_partial_fill.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "PARTIAL_KEEPS_MORE_THAN_DEFER"} |
| etf_book_capacity_production_fills | `scripts/etf_book_capacity_production_fills.py` | CURRENT | drift | selftest 12/12 PASS |
| etf_book_capacity_ruler_matrix | `scripts/etf_book_capacity_ruler_matrix.py` | CURRENT | drift | selftest 14/14 PASS |
| etf_book_capacity_worst_day | `scripts/etf_book_capacity_worst_day.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "NO_REBALANCE_CLEARS_THE_GATE"} |
| etf_book_class_cap_year_axis | `scripts/etf_book_class_cap_year_axis.py` | CURRENT | drift | CHECK OK: cell=N35_R20 rungs=6 verdict=CAP_DOES_NOT_FIX_THE_YEAR_GATE cheapest=None |
| etf_book_class_weight_by_width | `scripts/etf_book_class_weight_by_width.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "WIDTH_BUYS_EQUITY", "arm": "N35_R20", "owner": "equity"} |
| etf_book_commodity_floor_attribution | `scripts/etf_book_commodity_floor_attribution.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "FLOOR_TOO_SMALL_TO_MATTER", "arm": 0.15} |
| etf_book_delivery_arm_excess | `scripts/etf_book_delivery_arm_excess.py` | CURRENT | drift | check ok: DELIVERY_SHAPE_DIFFERS_FROM_WIDTH, delivery ARM_MIXED, 57 windows, reproduction drift cagr 0.0e+00 |
| etf_book_fill_venue | `scripts/etf_book_fill_venue.py` | CURRENT | moved, drift | CHECK OK: INFORMATION_DOMINATES (gap +1.14pp, recovered -0.03pp, share -0.0263, budget NONE) |
| etf_book_industry_neutral_year_axis | `scripts/etf_book_industry_neutral_year_axis.py` | CURRENT | drift | CHECK OK: cell=N35_R20 rungs=7 verdict=INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE cheapest=None |
| etf_book_k_gap | `scripts/etf_book_k_gap.py` | CURRENT | drift | 规则要 **0.456630**、额度只给 **0.402137**（差 5.45pp）：这张单因此少买 **89 手 + 100 手 + 38 手 + 88 手 + 107 手**，按各自的价折成 **54,520.00 元**。 想先补 |
| etf_book_ladder_year_axis | `scripts/etf_book_ladder_year_axis.py` | CURRENT | moved, drift, changed | CHECK OK rungs=7 target_rung=6 year_verdict=CONDITIONAL verdict=THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING |
| etf_book_rank_ladder_width | `scripts/etf_book_rank_ladder_width.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE", "window": null} |
| etf_book_resid_repair | `scripts/etf_book_resid_repair.py` | CURRENT | moved, drift, changed | {"ok": true, "problems": [], "verdict": "REPAIR_PARTIAL", "window_dd_gain_pp": 4.4349} |
| etf_book_seat_mde | `scripts/etf_book_seat_mde.py` | CURRENT | moved, advanced, drift, changed | {"published": "SEAT_TARGET_NOT_REACHED", "recomputed": "SEAT_TARGET_NOT_REACHED", "seats": 30, "checks": {"verdict_reder |
| etf_book_veto_window_sweep | `scripts/etf_book_veto_window_sweep.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "MIXED", "n_windows": 24, "fresh_share": 0.4286, "fresh_median_pp": 0.1885, "car |
| etf_book_voltarget_dial | `scripts/etf_book_voltarget_dial.py` | CURRENT | moved, drift | check OK: verdict=EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL joint=3/3 vt08_bind=0.845238 vt12_bind=0.440476 |
| etf_book_voltarget_phase | `scripts/etf_book_voltarget_phase.py` | CURRENT | drift, changed | voltarget_phase --check OK {'cells': 16, 'share_up': 1.0, 'median_pp': 1.5, 'noise_pp': 1.81} -> within noise: the arm w |
| etf_book_width_gate_headroom | `scripts/etf_book_width_gate_headroom.py` | CURRENT | drift | CHECK OK: CASH_LEG_IS_TOO_EXPENSIVE / w_star 0.325 / cagr 0.052 / cutoff 2026-12-09 |
| etf_book_width_neighbors | `scripts/etf_book_width_neighbors.py` | CURRENT | behind | CHECK_OK SIX_NAMES_SURVIVES_EVERY_CLOCK across clocks 10/20/40 |
| etf_book_width_vol_tradeoff | `scripts/etf_book_width_vol_tradeoff.py` | CURRENT | drift | check OK verdict=VOL_TARGET_FIXES_RISK_BUT_COSTS_RETURN arms=4 cutoff=2026-12-04 |
| sibling_entry | `scripts/etf_book_sibling_entry.py` | CURRENT | moved | [sibling_entry] CHECK_OK the ticket already buys the cheapest live ticker of every index it holds: no swap saves anythin |
| swap_convergence | `scripts/etf_book_swap_convergence.py` | CURRENT | behind, moved, changed | CHECK_OK measured=0 |
| swap_effect | `scripts/etf_book_swap_effect.py` | CURRENT | drift | CHECK_OK rows=0 level=None path=None combined=None |
| swap_units | `scripts/etf_book_swap_units.py` | CURRENT | drift | CHECK_OK rows=0 shares=None lots=None realised=None |
| toll_scope | `scripts/etf_book_toll_scope.py` | CURRENT | moved, drift, changed | CHECK_OK |
| trial_labor_direction_audit | `scripts/trial_labor_direction_audit.py` | CURRENT | drift | CHECK OK: DIRECTION_BLIND_MEMBERS_NAMED / faces 5 / admitted 2 / negative 2 |

## 这张面不回答什么

- 它不判这些面算得对不对：`CURRENT` 只说明此刻是绿的，`PERMANENT_RED` 只说明它红了且没有写者会被买。

- 源码里出现 STALE 不等于运行时一定会印（词可能在另一条分支上），反向也只对本次运行成立——所以 live 列带着每条腿脚本的摘要，脚本一改这张面的 live 列就 STALE。

- 只查 `s6_chain_bmc.py` 的 LEGS 表；冒烟腿与人工跑的面不在射程。

复现：`python scripts\chain_contract_word_audit.py run`（只跑候选腿，约 24.1s）；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。

