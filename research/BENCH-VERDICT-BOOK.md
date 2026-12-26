generated 2026-12-26T20:44:00+08:00
evidence_cutoff 2026-12-20

门票面 54 张 → 判词行 124 行

| 处置 | 行数 | 意思 |
|---|---|---|
| EXHAUSTED | 77 | 同一配方跑过并给出了负结论——再跑一遍买的是第二个负结论 |
| CANDIDATE | 7 | 还活着，值得往钱的方向推 |
| DATA_GAP | 1 | 没算，缺面板 |
| REVALIDATED | 1 | 复验通行证，不是策略 |
| OTHER | 37 | 判词不在这四类里，按原词读 |

## 还活着的结论（7 行压成 5 个问题）

| 问题卡 | 臂 | 判词 | 证据 |
|---|---|---|---|
| basis_timing_perm | - | SIGNIFICANT | results/bench_basis_timing_perm.json @94409db1b8e0 |
| basis_timing_size | - | GO | results/bench_basis_timing_size.json @cbd69812bf17 |
| census_commodity | variant=tsmom|{'lookback': 120, 'skip': 21}|ls, variant=tsmom|{'lookback': 250, 'skip': 21}|ls | GO | results/bench_census_commodity.json @439853fc21b0 |
| fut_trend_volfilter | variant=B_filtered | GO | results/bench_fut_trend_volfilter.json @a7f037a40753 |
| robust_tsmom_commodity | variant=120d, variant=250d | GO | results/bench_robust_tsmom_commodity.json @e0b474690ec9 |

这一节只搬判词与证据，不追加任何新判定；行级数字与关卡在上面的分族表里。

## 同一条规则的两种读法

（basis_timing_perm、basis_timing_size 读的是同一对读数，本块只印一次；截止 2026-12-11）

- **IC**：carry 口径 +10.26%/年 vs 持有账户口径 +3.07%/年（空仓那半按 GC001 计息后 +4.37%）；对冲平衡价 7.19pp/年
- **IM**：carry 口径 +9.54%/年 vs 持有账户口径 +1.01%/年（空仓那半按 GC001 计息后 +1.79%）；对冲平衡价 8.53pp/年

读法：carry 是价差对自己名义的收益，账户口径是同一个规则、同一批日子按账户权益记的结果——两张面各说各的，都不是新的判词（来源 results/basis_timing_frames/FRAMES.json、results/basis_timing_cash/CASH.json）。

## 离下单还差什么（每个活结论一行）

**basis_timing_perm**
- 成本：按 1.5 bp/边计；另两项已实测（IC/IM 两腿）：资金 -0.0897/-0.0776 pp（GC001 年化·12% 保证金率）+ 冲击 -0.1447/-0.1058 pp（按本策略自测年换手 46.69/35.74 次）→ 毛 11.02/10.19 → 净 10.76/9.99；两项合计吃掉毛收成 2.13/1.8%，面判 GO_SURVIVES_THE_TWO_COSTS——成本不是缺口，卡住的是资本（results/bench_basis_timing_perm.json；成本取自 results/idx_fut_basis_funding_gap.json）
- 资本线 IC：首档 1 手要 ￥1,187,469，本金 ￥1,000,000，差 ￥187,469（18.75%）；可执行票状态 WITHDRAWN（results/idx_fut_carry_open_capital.json @2026-12-20T19:18:03+08:00）
- 资本线 IM：首档 1 手要 ￥1,173,123，本金 ￥1,000,000，差 ￥173,123（17.31%）；可执行票状态 WITHDRAWN（results/idx_fut_carry_open_capital.json @2026-12-20T19:18:03+08:00）
- 容量：CAPACITY_OK_AND_SIZED·总容量 4183.1× 本书（results/bench_basis_capacity.json @2026-12-26T19:21:53+08:00）
- 可下单条件：成本按声明的 bp 计 且 IC/IM 首档 1 手买得起（未过） 且 容量至少 1 倍本书。今天卡在：资本线 IC、资本线 IM

**basis_timing_size**
- 成本：按 1.5 bp/边计；另两项已实测（IC/IM 两腿）：资金 -0.0897/-0.0776 pp（GC001 年化·12% 保证金率）+ 冲击 -0.1447/-0.1058 pp（按本策略自测年换手 46.69/35.74 次）→ 毛 11.02/10.19 → 净 10.76/9.99；两项合计吃掉毛收成 2.13/1.8%，面判 GO_SURVIVES_THE_TWO_COSTS——成本不是缺口，卡住的是资本（results/bench_basis_timing_size.json；成本取自 results/idx_fut_basis_funding_gap.json）
- 资本线 IC：首档 1 手要 ￥1,187,469，本金 ￥1,000,000，差 ￥187,469（18.75%）；可执行票状态 WITHDRAWN（results/idx_fut_carry_open_capital.json @2026-12-20T19:18:03+08:00）
- 资本线 IM：首档 1 手要 ￥1,173,123，本金 ￥1,000,000，差 ￥173,123（17.31%）；可执行票状态 WITHDRAWN（results/idx_fut_carry_open_capital.json @2026-12-20T19:18:03+08:00）
- 容量：CAPACITY_OK_AND_SIZED·总容量 4183.1× 本书（results/bench_basis_capacity.json @2026-12-26T19:21:53+08:00）
- 可下单条件：成本按声明的 bp 计 且 IC/IM 首档 1 手买得起（未过） 且 容量至少 1 倍本书。今天卡在：资本线 IC、资本线 IM

**census_commodity**
- 脸级判词：这张卡自己的证据面判 **CENSUS_LEANS_POSITIVE**，行上的 GO 是单臂/单相读数——面自己没认这个 GO。差在哪：14 臂里 2 臂 GO，面判词描述的是空间、不下单，看臂；已 GO 的 tsmom lookback=120,skip=21 ls、tsmom lookback=250,skip=21 ls，最近的未过臂 tsmom lookback=250,skip=21 long 年化 4.54%，它的面没公布检查明细，只给读数：夏普 0.752、样本外年化 8.39%. 复验的价：不值得再烧——面的话由自家 2/14 臂 GO 支撑，缺的是票不是证据（results/bench_census_commodity.json；价取自 results/bench_face_verdict_cost.json）
- 成本：按 3 bp/边计；无冲击曲线、无保证金资金成本（results/bench_census_commodity.json）
- 资本线 AU：首档 1 手要 ￥4,658,262，本金 ￥1,000,000，差 ￥3,658,262（365.83%）；可执行票状态 WITHDRAWN（results/bench_cmdty_open_capital.json @2026-12-12T07:01:18+08:00）
- 资本线 RB：首档 1 手要 ￥61,049，本金 ￥1,000,000 够，余 ￥938,951（93.90%）；可执行票状态 OPEN（results/bench_cmdty_open_capital.json @2026-12-12T07:01:18+08:00）
- 资本线 SC：首档 1 手要 ￥7,212,061，本金 ￥1,000,000，差 ￥6,212,061（621.21%）；可执行票状态 WITHDRAWN（results/bench_cmdty_open_capital.json @2026-12-12T07:01:18+08:00）
- 容量：CAPACITY_OK_FOR_THIS_BOOK·总容量 3994.1× 本书（results/bench_cmdty_capacity.json @2026-12-12T07:01:16+08:00）
- 可下单条件：面认这个结论（未过） 且 成本按声明的 bp 计 且 AU/SC 首档 1 手买得起（未过） 且 RB 首档 1 手买得起 且 容量至少 1 倍本书。今天卡在：面判词、资本线 AU、资本线 SC

**fut_trend_volfilter**
- 脸级判词：这张卡自己的证据面判 **FILTER_NO_EFFECT**，行上的 GO 是单臂/单相读数——面自己没认这个 GO。差在哪：2 臂里 1 臂 GO；已 GO 的 B_filtered，最近的未过臂 A_unfiltered 年化 9.05%，置换 p=0，它的面没公布检查明细，只给读数：夏普 0.754、样本外年化 18.78%. 复验的价：要 24.1 年数据才拉进目标分辨率→超过二十年，不是计划（results/bench_fut_trend_volfilter.json；价取自 results/bench_face_verdict_cost.json）
- 成本：按 3 bp/边计；无冲击曲线、无保证金资金成本（results/bench_fut_trend_volfilter.json）
- 容量：没有任何面量过这本书的容量（未测，不是零）
- 可下单条件：面认这个结论（未过） 且 成本按声明的 bp 计 且 容量至少 1 倍本书（未测）。今天卡在：面判词；另有未测：容量

**robust_tsmom_commodity**
- 脸级判词：这张卡自己的证据面判 **UNSTABLE_ACROSS_PARAMS**，行上的 GO 是单臂/单相读数——面自己没认这个 GO。差在哪：3 臂里 2 臂 GO；已 GO 的 120d、250d，最近的未过臂 60d 年化 1.52%，低于它自己的分辨率线 3.86%（还差 2.34pp），挡它的检查 H1 全程、H2 样本外、H5 置换，置换 p=0.45. 复验的价：不值得再烧——分辨率 3.86pp 已细于目标 5pp，读出 1.52%：测得够，却没有 edge（results/bench_robust_tsmom_commodity.json；价取自 results/bench_face_verdict_cost.json）
- 成本：按 3 bp/边计；另两项已实测：价差 0.0382 + 冲击 0.0042 + 资金 0.2084 = 0.2508 pp/年（250d 臂）；补上后 8% 目标下超额 2.101 pp/年，面判 NET_SURVIVES_THE_TWO_COSTS——成本不是缺口（results/bench_robust_tsmom_commodity.json；成本取自 results/bench_cmdty_impact_funding.json）
- 资本线 AU：首档 1 手要 ￥4,658,262，本金 ￥1,000,000，差 ￥3,658,262（365.83%）；可执行票状态 WITHDRAWN（results/bench_cmdty_open_capital.json @2026-12-12T07:01:18+08:00）
- 资本线 RB：首档 1 手要 ￥61,049，本金 ￥1,000,000 够，余 ￥938,951（93.90%）；可执行票状态 OPEN（results/bench_cmdty_open_capital.json @2026-12-12T07:01:18+08:00）
- 资本线 SC：首档 1 手要 ￥7,212,061，本金 ￥1,000,000，差 ￥6,212,061（621.21%）；可执行票状态 WITHDRAWN（results/bench_cmdty_open_capital.json @2026-12-12T07:01:18+08:00）
- 容量：CAPACITY_OK_FOR_THIS_BOOK·总容量 3994.1× 本书（results/bench_cmdty_capacity.json @2026-12-12T07:01:16+08:00）
- 可下单条件：面认这个结论（未过） 且 成本按声明的 bp 计 且 AU/SC 首档 1 手买得起（未过） 且 RB 首档 1 手买得起 且 容量至少 1 倍本书。今天卡在：面判词、资本线 AU、资本线 SC

读法：这些行不是新的判词，是把「还差什么」从各自的面上取过来——写着「未测」的地方是没有人量过，不是量出来是零。

## A 股选股（astock）· 4 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| astock_lowvol | - | NO_EDGE | EXHAUSTED | 6.12% | 0.93pp | - | - | 4/5 缺 H5_excess_ge_2pct_t_ge_1.5 | results/bench_astock_lowvol.json @7ba6b8bd4a35 |
| astock_resid_industry_reuse | arm1 | ONE_YEAR_STORY | OTHER | 3.76% | - | - | - | - | results/astock_rankind_stability.json @6507fdcbb65b |
| astock_resid_industry_reuse | arm2 | ONE_YEAR_STORY | OTHER | 3.76% | - | - | - | - | results/astock_rankind_stability.json @6507fdcbb65b |
| astock_resid_industry_reuse | arm3 | ONE_YEAR_STORY | OTHER | 3.76% | - | - | - | - | results/astock_rankind_stability.json @6507fdcbb65b |

## basis（basis）· 5 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| basis_timing_funding_impact | - | ANSWERED_ELSEWHERE_BY_IDX_FUT_BASIS_FUNDING_GAP | OTHER | - | - | - | - | - | results/idx_fut_basis_funding_gap.json @3d39a9ad3772 |
| basis_timing_timing_vs_exposure | - | IF +6.20% vs 1.48%（+4.72pp，移位 p=0.008）、IH +5.07% vs 1.42%（+3.65pp，p=0.056）两条腿过判；IC +3.05% vs 1.04%（+2.01pp，p=0.416）与 IM +1.01% vs -0.29%（+1.30pp，p=0.552）只是减仓，挑日子的信息量测不出来。当年过判的 IC/IM 恰是扛不住对照的两条。 | OTHER | - | - | - | - | - | - |
| basis_capacity | - | CAPACITY_OK_AND_SIZED | OTHER | - | - | - | - | 3/3 | results/bench_basis_capacity.json @de3f12bacfd4 |
| basis_timing_size | - | GO | CANDIDATE | 10.28% | - | - | -1.89% | - | results/bench_basis_timing_size.json @cbd69812bf17 |
| basis_timing_perm | - | SIGNIFICANT | CANDIDATE | 10.28% | 7.35pp | - | - | - | results/bench_basis_timing_perm.json @94409db1b8e0 |

## 国债/债券（bond）· 7 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| bond_curve | T-TF:zrev | NO_EDGE | EXHAUSTED | 1.69% | - | 0.426 | -12.6% | 1/5 缺 H1_full_ge_4pct,H2_oos_ge_3pct_and_sr_ge_0.4,H3_both_halves_positive,H4_drop_best_year_ge_1.5pct | results/bench_bond_curve.json @55c718a12761 |
| bond_curve | T-TF:trend | NO_EDGE | EXHAUSTED | -1.77% | - | -0.39 | -19.27% | 0/5 缺 H1_full_ge_4pct,H2_oos_ge_3pct_and_sr_ge_0.4,H3_both_halves_positive,H4_drop_best_year_ge_1.5pct,H5_control_p_lt_0.05 | results/bench_bond_curve.json @55c718a12761 |
| bond_curve | T-TS:zrev | NO_EDGE | EXHAUSTED | -1.17% | - | -0.188 | -21.93% | 0/5 缺 H1_full_ge_4pct,H2_oos_ge_3pct_and_sr_ge_0.4,H3_both_halves_positive,H4_drop_best_year_ge_1.5pct,H5_control_p_lt_0.05 | results/bench_bond_curve.json @55c718a12761 |
| bond_curve | T-TS:trend | NO_EDGE | EXHAUSTED | -1.83% | - | -0.308 | -27.96% | 0/5 缺 H1_full_ge_4pct,H2_oos_ge_3pct_and_sr_ge_0.4,H3_both_halves_positive,H4_drop_best_year_ge_1.5pct,H5_control_p_lt_0.05 | results/bench_bond_curve.json @55c718a12761 |
| bond_curve | TF-TS:zrev | NO_EDGE | EXHAUSTED | -0.78% | - | -0.183 | -12.74% | 0/5 缺 H1_full_ge_4pct,H2_oos_ge_3pct_and_sr_ge_0.4,H3_both_halves_positive,H4_drop_best_year_ge_1.5pct,H5_control_p_lt_0.05 | results/bench_bond_curve.json @55c718a12761 |
| bond_curve | TF-TS:trend | NO_EDGE | EXHAUSTED | -3.53% | - | -0.894 | -28.83% | 0/5 缺 H1_full_ge_4pct,H2_oos_ge_3pct_and_sr_ge_0.4,H3_both_halves_positive,H4_drop_best_year_ge_1.5pct,H5_control_p_lt_0.05 | results/bench_bond_curve.json @55c718a12761 |
| bond_defensive | - | NO_EDGE | EXHAUSTED | - | - | - | - | 4/5 缺 H3_positive_in_both_bear_years | results/bench_bond_defensive.json @1cf97d5e1c28 |

## card12（card12）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| card12_capacity_toll_at_floor | - | - | UNKNOWN | - | - | - | - | - | - |

## cb（cb）· 2 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| cb_dual_low_reuse | - | NO_EDGE | EXHAUSTED | 7.64% | - | - | - | - | results/cb_dual_low.json @8d51e3e66ad5 |
| cb_floor | - | CLOSED_AT_POWER | OTHER | - | - | - | - | 0/5 缺 H1_excess_ge_2pp,H2_both_halves_positive,H3_mde_le_5pp,H4_beats_random_control,H5_survives_double_cost | results/bench_cb_floor.json @951d0cf1b532 |

## census（census）· 39 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| census_index_futures | variant=ma_cross|{'fast': 20, 'slow': 60}|long | NO_EDGE | EXHAUSTED | 1.42% | - | 0.195 | -28.73% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 20, 'slow': 60}|ls | NO_EDGE | EXHAUSTED | -0.08% | - | 0.056 | -28.23% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 50, 'slow': 100}|long | NO_EDGE | EXHAUSTED | 4.12% | - | 0.461 | -29.96% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 50, 'slow': 100}|ls | UNINFORMATIVE_AT_TARGET | OTHER | 5.5% | - | 0.494 | -25.51% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 50, 'slow': 200}|long | NO_EDGE | EXHAUSTED | 3.98% | - | 0.453 | -22.69% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 50, 'slow': 200}|ls | UNINFORMATIVE_AT_TARGET | OTHER | 6.78% | - | 0.6 | -17.6% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 100, 'slow': 200}|long | NO_EDGE | EXHAUSTED | 2.48% | - | 0.299 | -22.84% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=ma_cross|{'fast': 100, 'slow': 200}|ls | NO_EDGE | EXHAUSTED | 3.77% | - | 0.368 | -23.36% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=tsmom|{'lookback': 60, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 3.25% | - | 0.387 | -30.47% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=tsmom|{'lookback': 60, 'skip': 21}|ls | NO_EDGE | EXHAUSTED | 3.64% | - | 0.356 | -27.95% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=tsmom|{'lookback': 120, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 2.75% | - | 0.333 | -30.45% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=tsmom|{'lookback': 120, 'skip': 21}|ls | NO_EDGE | EXHAUSTED | 3.56% | - | 0.348 | -26.02% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=tsmom|{'lookback': 250, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 2.39% | - | 0.301 | -15.83% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=tsmom|{'lookback': 250, 'skip': 21}|ls | NO_EDGE | EXHAUSTED | 3.54% | - | 0.352 | -24.17% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=donchian|{'entry': 20, 'exit': 10}|long | NO_EDGE | EXHAUSTED | 0.75% | - | 0.122 | -30.44% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=donchian|{'entry': 20, 'exit': 10}|ls | NO_EDGE | EXHAUSTED | -2.93% | - | -0.185 | -44.43% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=donchian|{'entry': 40, 'exit': 15}|long | NO_EDGE | EXHAUSTED | 0.06% | - | 0.067 | -29.63% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=donchian|{'entry': 40, 'exit': 15}|ls | NO_EDGE | EXHAUSTED | -1.2% | - | -0.035 | -34.48% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=donchian|{'entry': 55, 'exit': 20}|long | NO_EDGE | EXHAUSTED | 1.4% | - | 0.174 | -25.53% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_index_futures | variant=donchian|{'entry': 55, 'exit': 20}|ls | NO_EDGE | EXHAUSTED | -0.11% | - | 0.052 | -26.41% | - | results/bench_census_index_futures.json @ea7da17c1f95 |
| census_commodity | variant=tsmom|{'lookback': 60, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 2.76% | - | 0.45 | -20.15% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=tsmom|{'lookback': 60, 'skip': 21}|ls | NO_EDGE | EXHAUSTED | 1.52% | - | 0.219 | -20.51% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=tsmom|{'lookback': 120, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 4.42% | - | 0.714 | -16.13% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=tsmom|{'lookback': 120, 'skip': 21}|ls | GO | CANDIDATE | 4.99% | - | 0.623 | -21.74% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=tsmom|{'lookback': 250, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 4.54% | - | 0.752 | -13.7% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=tsmom|{'lookback': 250, 'skip': 21}|ls | GO | CANDIDATE | 5.19% | - | 0.665 | -18.88% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=ma_cross|{'fast': 20, 'slow': 60}|long | NO_EDGE | EXHAUSTED | 3.02% | - | 0.476 | -19.95% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=ma_cross|{'fast': 20, 'slow': 60}|ls | NO_EDGE | EXHAUSTED | 2.46% | - | 0.322 | -26.49% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=ma_cross|{'fast': 50, 'slow': 200}|long | NO_EDGE | EXHAUSTED | 4.35% | - | 0.691 | -22.28% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=ma_cross|{'fast': 50, 'slow': 200}|ls | NO_EDGE | EXHAUSTED | 4.09% | - | 0.502 | -21.5% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=donchian|{'entry': 20, 'exit': 10}|long | NO_EDGE | EXHAUSTED | 3.37% | - | 0.406 | -35.21% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=donchian|{'entry': 20, 'exit': 10}|ls | NO_EDGE | EXHAUSTED | 2.07% | - | 0.278 | -32.07% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=donchian|{'entry': 55, 'exit': 20}|long | NO_EDGE | EXHAUSTED | 2.08% | - | 0.27 | -30.41% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_commodity | variant=donchian|{'entry': 55, 'exit': 20}|ls | NO_EDGE | EXHAUSTED | 1.82% | - | 0.248 | -29.82% | - | results/bench_census_commodity.json @439853fc21b0 |
| census_bond_futures | variant=tsmom|{'lookback': 60, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 3.21% | - | 0.525 | -11.64% | - | results/bench_census_bond_futures.json @7711b8af20c3 |
| census_bond_futures | variant=tsmom|{'lookback': 120, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 3.21% | - | 0.512 | -13.59% | - | results/bench_census_bond_futures.json @7711b8af20c3 |
| census_bond_futures | variant=tsmom|{'lookback': 250, 'skip': 21}|long | NO_EDGE | EXHAUSTED | 2.84% | - | 0.455 | -14.48% | - | results/bench_census_bond_futures.json @7711b8af20c3 |
| census_bond_futures | variant=ma_cross|{'fast': 20, 'slow': 60}|long | NO_EDGE | EXHAUSTED | 1.92% | - | 0.342 | -17.89% | - | results/bench_census_bond_futures.json @7711b8af20c3 |
| census_bond_futures | variant=ma_cross|{'fast': 50, 'slow': 200}|long | NO_EDGE | EXHAUSTED | 4.02% | - | 0.629 | -11.22% | - | results/bench_census_bond_futures.json @7711b8af20c3 |

## dca（dca）· 2 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| dca_money_weighted_vs_index | - | DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX | OTHER | - | - | - | - | - | - |
| dca_calendar_day_sensitivity | - | DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER | OTHER | - | - | - | - | - | results/etf_book_dca_day_offset.json @49ec1eeb44a9 |

## execution（execution）· 4 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| execution_line_1pct_vs_5pct | same_day_uncapped | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | OTHER | - | - | 1.019 | - | - | results/etf_book_split_fill.json @4b564ec4db1c |
| execution_line_1pct_vs_5pct | split_1d_at_cap | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | OTHER | - | - | 1.036 | - | - | results/etf_book_split_fill.json @4b564ec4db1c |
| execution_line_1pct_vs_5pct | split_2d_at_cap | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | OTHER | - | - | 0.995 | - | - | results/etf_book_split_fill.json @4b564ec4db1c |
| execution_line_1pct_vs_5pct | split_3d_at_cap | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | OTHER | - | - | 0.996 | - | - | results/etf_book_split_fill.json @4b564ec4db1c |

## factor（factor）· 4 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| factor_family_saturation | arm1 | NO_GAIN | OTHER | - | - | - | - | - | results/etf_factor_family_scan.json @5bd955e6adbe |
| factor_family_saturation | arm2 | NO_GAIN | OTHER | - | - | - | - | - | results/etf_factor_family_scan.json @5bd955e6adbe |
| factor_family_saturation | arm3 | NO_GAIN | OTHER | - | - | - | - | - | results/etf_factor_family_scan.json @5bd955e6adbe |
| factor_family_saturation | arm4 | NO_GAIN | OTHER | - | - | - | - | - | results/etf_factor_family_scan.json @5bd955e6adbe |

## floor（floor）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| floor_refresh_cadence | - | GAP_IS_A_FORWARD_LABEL | OTHER | - | - | - | - | - | results/etf_book_floor_refresh_cadence.json @65bb635a963d |

## 期货趋势族（fut）· 8 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| fut_cash_sawtooth_single_leg | - | NO_SINGLE_LEG_EXPRESSION | OTHER | - | - | - | - | - | - |
| fut_trend_volfilter | variant=A_unfiltered | UNINFORMATIVE_AT_TARGET | OTHER | 9.05% | - | 0.754 | -26.21% | 5/5 | results/bench_fut_trend_volfilter.json @a7f037a40753 |
| fut_trend_volfilter | variant=B_filtered | GO | CANDIDATE | 8.36% | - | 0.79 | -23.18% | 5/5 | results/bench_fut_trend_volfilter.json @a7f037a40753 |
| fut_trend | tsmom | NO_EDGE | EXHAUSTED | 6.85% | - | 0.555 | -23.05% | 4/5 缺 H5_control_p_lt_0.05 | results/bench_fut_trend.json @1d697547790d |
| fut_trend | ma_cross | NO_EDGE_REPACKAGES_BETA | EXHAUSTED | 14.01% | - | 1.032 | -20.86% | 5/5 | results/bench_fut_trend.json @1d697547790d |
| fut_trend | donchian | NO_EDGE | EXHAUSTED | -1.76% | - | -0.06 | -39.48% | 1/5 缺 H1_full_ge_6pct,H3_both_halves_positive,H4_drop_best_year_ge_2pct,H5_control_p_lt_0.05 | results/bench_fut_trend.json @1d697547790d |
| fut_trend | reversal | NO_EDGE | EXHAUSTED | -0.37% | - | 0.041 | -35.78% | 0/5 缺 H1_full_ge_6pct,H2_oos_ge_4pct_and_sr_ge_0.5,H3_both_halves_positive,H4_drop_best_year_ge_2pct,H5_control_p_lt_0.05 | results/bench_fut_trend.json @1d697547790d |
| fut_trend | xs_mom | NO_EDGE | EXHAUSTED | 4.67% | - | 0.376 | -30.9% | 3/5 缺 H1_full_ge_6pct,H5_control_p_lt_0.05 | results/bench_fut_trend.json @1d697547790d |

## idx（idx）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| idx_fut_basis_reuse | - | {"IC_net_carry_pp": 4.15, "IF_net_carry_pp": 0.74, "IH_net_carry_pp": 1.74, "IM_net_carry_pp": 5.89, "booked": "IC/IF/IM admitted at default cost (idx_fut_real_nav: booked)", "kind": "reuse"} | OTHER | - | - | - | - | - | results/idx_fut_basis.json @0213129680f5 |

## k（k）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| k_rule_vs_ticket_gap_money | - | GAP_IS_CALIBER | OTHER | - | - | - | - | - | results/etf_book_k_rule_gap_series.json @7457602b882e |

## minute（minute）· 2 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| minute_intraday_reversal | - | NO_EDGE_AFTER_COST | EXHAUSTED | - | - | - | - | - | results/minute_intraday_reversal_judgment.json @3b66441a499a |
| minute_intraday_momentum_payoff | - | NO_EDGE_AFTER_COST | EXHAUSTED | - | - | - | - | - | results/minute_intraday_momentum_payoff.json @ff0e5f62c0d2 |

## options（options）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| options_vol_premium | - | - | DATA_GAP | - | - | - | - | - | - |

## 横截面配对（多最强空最弱）（pair）· 4 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| pair_index_60d | arm1 | NO_EDGE | EXHAUSTED | 2.97% | - | 0.273 | -37.8% | 1/5 缺 H1_full_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_pair_index_60d.json @a023af61232b |
| pair_all10_60d | arm1 | NO_EDGE | EXHAUSTED | 1.41% | - | 0.17 | -58.88% | 1/5 缺 H1_full_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_pair_all10_60d.json @5379b8b0fb88 |
| pair_commodity_60d | arm1 | NO_EDGE | EXHAUSTED | 1.3% | - | 0.169 | -58.88% | 1/5 缺 H1_full_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_pair_commodity_60d.json @b8cf6cb6e60e |
| pair_bond_curve_60d | arm1 | NO_EDGE | EXHAUSTED | -1.91% | - | -0.299 | -20.52% | 0/5 缺 H1_full_ge,H2_oos_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_pair_bond_curve_60d.json @eec412e55ad2 |

## paper（paper）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| paper_basis_timing | - | TRACKING | OTHER | - | - | - | - | - | results/paper_basis_timing/STATE.json @36855d279b08 |

## permit（permit）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| permit_value_clock_identifiability | - | CLOCK_IDENTIFIABLE | OTHER | - | - | - | - | - | results/bench_permit_value_clock_identifiability.json @81faecf02493 |

## premium（premium）· 2 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| premium_universe_self_feeding | - | UNIVERSE_DECAY_IS_SELF_FEEDING | OTHER | - | - | - | - | - | - |
| premium_universe_restore_check | - | UNIVERSE_RESTORED_AT_NEXT_BOARD | OTHER | - | - | - | - | - | results/bench_premium_universe_restore_check.json @aff3aff09a2c |

## rebal10（rebal10）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| rebal10_capacity_at_capital | - | ARM_UNDECIDABLE_AT_20M | OTHER | - | - | - | - | - | - |

## rebalance（rebalance）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| rebalance_day_funding | - | UNDERPOWERED_GAP_BELOW_LINE | OTHER | - | - | - | - | - | - |

## repo（repo）· 11 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| repo_ladder | arm1 | BASELINE_REFERENCE | OTHER | - | - | - | - | 2/5 缺 H1_pickup,H2_both_halves,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm2 | NO_EDGE | EXHAUSTED | - | - | - | - | 2/5 缺 H1_pickup,H2_both_halves,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm3 | NO_EDGE | EXHAUSTED | - | - | - | - | 2/5 缺 H1_pickup,H2_both_halves,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm4 | NO_EDGE | EXHAUSTED | - | - | - | - | 3/5 缺 H1_pickup,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm5 | NO_EDGE | EXHAUSTED | - | - | - | - | 3/5 缺 H1_pickup,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm6 | NO_EDGE | EXHAUSTED | - | - | - | - | 3/5 缺 H1_pickup,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm7 | NO_EDGE | EXHAUSTED | - | - | - | - | 3/5 缺 H3_worst_year,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm8 | NO_EDGE | EXHAUSTED | - | - | - | - | 2/5 缺 H1_pickup,H3_worst_year,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm9 | NO_EDGE | EXHAUSTED | - | - | - | - | 1/5 缺 H1_pickup,H2_both_halves,H3_worst_year,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm10 | NO_EDGE | EXHAUSTED | - | - | - | - | 1/5 缺 H1_pickup,H2_both_halves,H3_worst_year,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |
| repo_ladder | arm11 | NO_EDGE | EXHAUSTED | - | - | - | - | 1/5 缺 H1_pickup,H2_both_halves,H3_worst_year,H5_double_fee | results/bench_repo_ladder.json @250aa773132d |

## return（return）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| return_skew_seventh_factor | - | NO_GAIN | OTHER | - | - | - | - | - | - |

## 复验通行证（不是策略）（revalidate）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| revalidate | - | ALL_HOLD | REVALIDATED | - | - | - | - | - | results/bench_revalidate.json @11019c24dece |

## reversal（reversal）· 2 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| reversal_index_5d | arm1 | NO_EDGE | EXHAUSTED | 2.28% | - | 0.29 | -19.72% | 3/5 缺 H1_full_ge,H3_both_halves | results/bench_reversal_index_5d.json @64f1315dcf7a |
| reversal_commodity_5d | arm1 | NO_EDGE | EXHAUSTED | -4.2% | - | -0.452 | -59.71% | 0/5 缺 H1_full_ge,H2_oos_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_reversal_commodity_5d.json @32194f3e4e12 |

## robust（robust）· 9 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| robust_ma_index | variant=20_50 | NO_EDGE | EXHAUSTED | -0.96% | - | -0.016 | -32.65% | 1/5 缺 H1_full_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_robust_ma_index.json @cdca7c311909 |
| robust_ma_index | variant=50_100 | UNINFORMATIVE_AT_TARGET | OTHER | 5.5% | - | 0.494 | -25.51% | 5/5 | results/bench_robust_ma_index.json @cdca7c311909 |
| robust_ma_index | variant=50_200 | UNINFORMATIVE_AT_TARGET | OTHER | 6.78% | - | 0.6 | -17.6% | 5/5 | results/bench_robust_ma_index.json @cdca7c311909 |
| robust_tsmom_commodity | variant=60d | NO_EDGE | EXHAUSTED | 1.52% | - | 0.219 | -20.51% | 2/5 缺 H1_full_ge,H2_oos_ge,H5_control | results/bench_robust_tsmom_commodity.json @e0b474690ec9 |
| robust_tsmom_commodity | variant=120d | GO | CANDIDATE | 4.99% | - | 0.623 | -21.74% | 5/5 | results/bench_robust_tsmom_commodity.json @e0b474690ec9 |
| robust_tsmom_commodity | variant=250d | GO | CANDIDATE | 5.19% | - | 0.665 | -18.88% | 5/5 | results/bench_robust_tsmom_commodity.json @e0b474690ec9 |
| robust_donchian_index | variant=20_10 | NO_EDGE | EXHAUSTED | -2.93% | - | -0.185 | -44.43% | 1/5 缺 H1_full_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_robust_donchian_index.json @c3f3cbff9b34 |
| robust_donchian_index | variant=40_15 | NO_EDGE | EXHAUSTED | -1.2% | - | -0.035 | -34.48% | 1/5 缺 H1_full_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_robust_donchian_index.json @c3f3cbff9b34 |
| robust_donchian_index | variant=55_20 | NO_EDGE | EXHAUSTED | -0.11% | - | 0.052 | -26.41% | 0/5 缺 H1_full_ge,H2_oos_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_robust_donchian_index.json @c3f3cbff9b34 |

## sawtooth（sawtooth）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| sawtooth_basis_attribution | - | SPREAD_ONLY (monotone with basis, permutation p=0.001, but no single leg reaches t=2) | OTHER | - | - | - | - | - | - |

## 单品种趋势（trend）· 5 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| trend_single_IC_long | arm1 | NO_EDGE | EXHAUSTED | 2.98% | - | 0.408 | -18.98% | 2/5 缺 H1_full_ge,H4_drop_best,H5_control | results/bench_trend_single_IC_long.json @7d2f548c6f8e |
| trend_single_AU_long | arm1 | NO_EDGE | EXHAUSTED | 7.95% | - | 0.941 | -29.21% | 4/5 缺 H5_control | results/bench_trend_single_AU_long.json @00469aff6b55 |
| trend_single_T_long | arm1 | NO_EDGE | EXHAUSTED | 3.09% | - | 0.706 | -5.65% | 4/5 缺 H5_control | results/bench_trend_single_T_long.json @a14718354323 |
| trend_single_RB_long | arm1 | NO_EDGE | EXHAUSTED | 0.5% | - | 0.106 | -32.33% | 1/5 缺 H1_full_ge,H2_oos_ge,H4_drop_best,H5_control | results/bench_trend_single_RB_long.json @3daec755a6f8 |
| trend_single_SC_long | arm1 | NO_EDGE | EXHAUSTED | -1.03% | - | -0.107 | -26.96% | 0/5 缺 H1_full_ge,H2_oos_ge,H3_both_halves,H4_drop_best,H5_control | results/bench_trend_single_SC_long.json @f0686b28611b |

## universe（universe）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| universe_liquidity_gate_width | - | GATE_WIDTH_IS_NOT_THE_SOURCE | OTHER | - | - | - | - | - | results/etf_book_liquidity_gate_width.json @f6810562c72a |

## y4（y4）· 1 行

| 卡 | 臂 | 判词 | 处置 | 净年化 | 超额 | 夏普 | 回撤 | 关卡 | 证据 |
|---|---|---|---|---|---|---|---|---|---|
| y4_denominator_shape | - | GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR | OTHER | - | - | - | - | - | - |

## 已问过的问题（同一问别付两次钱）

- 本册内没有相似度 ≥ 0.80 的重复问句；跨册查重仍需按问题文本自行比对。

## 缺证据的行

- 无：每张有结果路径的卡都能打开并取到字节摘要。

读法：EXHAUSTED 的行是本司已经付过钱的知识，它的价值不是「再试一次」而是「写下一张卡时先看这里」。CANDIDATE 的 0 行如果一直不动，说明钱不在银行这一侧——在赚钱线（基差 carry/容量/时点）那一侧。
