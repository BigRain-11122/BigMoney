# 哪些链腿永远不会自己好

> 生成 2026-12-26T21:25:48+0800 ｜ 链 `Tools\s6_chain_bmc.py` ｜ 581 腿 / 319 条带写者的腿

## 一句话

链只在探针自己印出 **STALE**（或“face missing”）时才付钱重生一张面（r1934/r1850 判例，这条规矩是对的——放宽它等于用重生把真缺陷抹掉）。于是凡是把「上游动了」写成 “behind / moved / advanced” 而从不写 STALE 的腿，就成了**永久红**：写者永远不会被买，面停在旧 bar 上，只有人手动跑一次才会绿。

读数：**319 条带写者的腿里 15 条不会说那个词，其中今天红着、且无法自愈的 1 条**。判词 **PERMANENT_REDS_PRESENT**。

## 逐腿

| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |
|---|---|---|---|---|
| cb_dual_low_seasoning | `scripts/cb_dual_low_seasoning.py` | PERMANENT_RED | （一个都没有） | [check] CHECK FAILED |
| etf_book_bond_bear_stress | `scripts/etf_book_bond_bear_stress.py` | CURRENT | （一个都没有） | check ok: 4 arms, base 8.95% -> flat 7.72%, gate 0.0 |
| etf_book_capacity_partial_fill | `scripts/etf_book_capacity_partial_fill.py` | CURRENT | moved, drift | {"ok": true, "problems": [], "verdict": "PARTIAL_KEEPS_MORE_THAN_DEFER"} |
| etf_book_class_cap_year_axis | `scripts/etf_book_class_cap_year_axis.py` | CURRENT | drift | CHECK OK: cell=N35_R20 rungs=6 verdict=CAP_DOES_NOT_FIX_THE_YEAR_GATE cheapest=None |
| etf_book_factor_survival | `scripts/etf_book_factor_survival.py` | CURRENT | drift, changed | check OK: verdict=SURVIVORS_EARN_LESS cutoff=2026-12-11 factors=6 survivors=5 source_check=SOURCE_DOES_NOT_MATCH_TODAY |
| etf_book_fill_venue | `scripts/etf_book_fill_venue.py` | CURRENT | moved, drift | CHECK OK: INFORMATION_DOMINATES (gap +1.14pp, recovered -0.03pp, share -0.0263, budget NONE) |
| etf_book_industry_neutral_year_axis | `scripts/etf_book_industry_neutral_year_axis.py` | CURRENT | drift | CHECK OK: cell=N35_R20 rungs=7 verdict=INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE cheapest=None |
| etf_book_no_trade_band | `scripts/etf_book_no_trade_band.py` | CURRENT | moved, drift | CHECK OK arms=6 verdict=NO_TRADE_BAND_DOES_NOT_PAY cutoff=2026-12-11 |
| etf_book_voltarget_phase | `scripts/etf_book_voltarget_phase.py` | CURRENT | drift, changed | voltarget_phase --check OK {'cells': 16, 'share_up': 1.0, 'median_pp': 1.5, 'noise_pp': 1.81} -> within noise: the arm w |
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

复现：`python scripts\chain_contract_word_audit.py run`（只跑候选腿，约 9.5s）；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。

