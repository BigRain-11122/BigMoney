# 量化线块面看板

generated 2026-12-26T21:21:09+08:00 | 块面 26 · 绿 16 · 红 9 · 不适用 1 | 队列待跑 0 | 线态 **STARVING**

线态读法：BUSY=队列有活；LEGIT_IDLE=全绿且无 pending（合法的空转）；STARVING=有红块却没活可干（等于断供）。不适用=该窗口没有可测的活（如占空比的分母为零），既不是通过也不是失败。

- 数据：6/7 绿
- 研究：5/5 绿
- 构造：1/3 绿
- 风控：0/2 绿
- 治理：4/9 绿 · 不适用 1

| 块面 | 粒度 | 席位 | 技能 | 状态 | 证据 | 红了怎么办 |
|---|---|---|---|---|---|---|
| 期货日线落地（10 品种）（D1_fut_daily） | 品种级：每个 csv 必须连续且最新 bar 等于最近交易日 | 数据管道席 | data-quality-checker | 🟢 GREEN | modal bar 2026-12-25 (100% of 1 sampled dates) | — |
| 指数日线（沪深300/500/50/1000）（D2_index_daily） | 指数级 | 数据管道席 | data-quality-checker | 🟢 GREEN | modal bar 2026-12-25 (100% of 1 sampled dates) | — |
| ETF 日线（1500+）（D3_etf_daily） | 标级 | 数据管道席 | data-quality-checker | 🟢 GREEN | modal bar 2026-12-25 (100% of 1 sampled dates) | — |
| A股日线面板（5000+）（D4_astock_daily） | 标级 + 面板缓存 | 数据管道席 | data-quality-checker | 🔴 RED | modal bar 2026-12-11 is 14d behind last weekday 2026-12-25 (73% of sample) | A股格子自动 DATA-BLOCKED |
| 转债面板（含退市，无生存者偏差）（D5_cb_panel） | 券级 | 数据管道席 | data-quality-checker | 🟢 GREEN | 2.1h old | — |
| 回购/现金利率（GC001 等）（D6_cash_rate） | 品种级 | 数据管道席 | data-quality-checker | 🟢 GREEN | modal bar 2026-12-25 (100% of 1 sampled dates) | — |
| 数据车道新鲜度看板（D7_lane_board） | 车道级 | 数据管道席 | data-quality-checker | 🟢 GREEN | 0.3h old | — |
| 候选假设队列（唯一入口）（R1_hypothesis_queue） | 假设级：每条必须有 decision/判据/车道/时限 | 研究席 | trade-hypothesis-ideator, gate-rigor | 🟢 GREEN | keys ok, 143.7h old | — |
| 试验场执行器（20 分钟 tick）（R2_bench_executor） | 格级 | 研究席 | quant-backtest-gate | 🟢 GREEN | 0.1h old | — |
| 判据冻结 + 功效闸（R3_gate_power） | 臂级：每臂要有 MDE 与目标边际比较 | 判据席 | quant-backtest-gate, gate-rigor | 🟢 GREEN | keys ok, 2.0h old | — |
| 新 bar 复验（判决翻转警报）（R4_revalidate） | 格级 | 复验席 | quant-backtest-gate | 🟢 GREEN | 2.0h old | — |
| 独立复算（另一套实现）（R5_independent_audit） | 结论级：每条被引用的绝对收益数至少一次独立复算 | 审计席 | quant-backtest-gate | 🟢 GREEN | keys ok, 2.0h old | — |
| 生产书持仓与 k 值（C1_book_positions） | 标的级 | 组合席 | position-sizer | 🔴 RED | 145.6h old > 30h | 生产书不可复现 |
| 成本模型（每格声明 bp/边与换手版本）（C2_cost_model） | 格级 | 成本席 | cost-ledger, quant-backtest-gate | 🔴 RED | no cost rate printed: dca_calendar_day_sensitivity, execution_line_1pct_vs_5pct, factor_family_saturation, universe_liquidity_gate_width, k_rule_vs_ticket_gap_money, floor_refresh_cadence, permit_value_clock_identifiability, premium_universe_restore_check | 毛收益冒充净收益 |
| 容量与冲击（ADV 口径）（C3_capacity） | 线级 | 容量席 | position-sizer | 🟢 GREEN | 0.7h old | — |
| 回撤断路器（C4_drawdown_guard） | 书级 | 风控席 | drawdown-circuit-breaker | 🔴 RED | 401.1h old > 120h | 风控盲区 |
| 纸盘净值对账（C5_paper_recon） | 账户级 | 对账席 | cost-ledger | 🔴 RED | 147.2h old > 30h | 账面不可信 |
| 试验台账（只追加）（G1_ledger） | run 级 | 记账席 | cost-ledger | 🟢 GREEN | 0.1h old | — |
| 轮报/日报（G2_round_report） | 轮级 | 轮报席 | session-handoff | 🔴 RED | newest write 314.0h ago > 40.0h | 读者看不到今天发生了什么 |
| 教训转化（每条否/警报→一条可查教训）（G3_lesson_loop） | 结论级 | 复盘席 | signal-postmortem | 🟢 GREEN | 2.0h old | — |
| CEO 一页纸（读者面）（G4_ceo_page） | 决策级 | 汇报席 | fleet-ops | 🔴 RED | 314.0h old > 40h | CEO 看到的是旧数 |
| 空转/闲置哨兵（G5_idle_sentinel） | 小时级 | 值守席 | fleet-ops | 🟢 GREEN | board 1.0h old | — |
| 自动化静默（子进程不得弹窗）（S1_silence） | 脚本级：每个自动化脚本的每一处子进程调用 | 值守席 | fleet-ops | 🟢 GREEN | 9 automation script(s) clean | — |
| 作业供给（队列+银行不得同时为空）（W1_supply） | 格级：预注册问题存量 | 研究席 | gate-rigor, quant-backtest-gate | 🔴 RED | no open question left; blocked on data: options_vol_premium | 补预注册问题（写进 WORK-BANK，须带判据与目标边际）——这是唯一必须人清的缺口 |
| 金融资料交接（清单+差异）（G6_ingest） | 文件级 / 车道级 | 数据管道席 | data-quality-checker, fleet-ops | 🔴 RED | diff is 640.5h old (max 168h) -- DASHENG -> FLUXGROUP: COMPLETE, 0 unexplained row(s), peer statement 765.9h old, diff 640.5h old | 读 reason：GAPS=按契约索取；peer has not spoken N h=对端沉默、本机无活可清，等对端重新出清单（禁把旧快照重算当验证） |
| 算力占空（常驻执行体）（P1_cpu_fill） | 5 分钟窗口级 | 算力调度席 | fleet-ops | ⬜ N/A | duty 0.0% < floor 60.0% but nothing was offered (units=0, waiting=0, STATE.verdict=STARVED) -- the floor has no work to measure, so supply is the open question, not duty (0.1h old) | — |

## 红块清单（带认领与动作）

- **A股日线面板（5000+）**（数据管道席）：modal bar 2026-12-11 is 14d behind last weekday 2026-12-25 (73% of sample) → A股格子自动 DATA-BLOCKED ｜可自动修复：需人工/需决策
- **生产书持仓与 k 值**（组合席）：145.6h old > 30h → 生产书不可复现 ｜可自动修复：需人工/需决策
- **成本模型（每格声明 bp/边与换手版本）**（成本席）：no cost rate printed: dca_calendar_day_sensitivity, execution_line_1pct_vs_5pct, factor_family_saturation, universe_liquidity_gate_width, k_rule_vs_ticket_gap_money, floor_refresh_cadence, permit_value_clock_identifiability, premium_universe_restore_check → 毛收益冒充净收益 ｜可自动修复：需人工/需决策
- **回撤断路器**（风控席）：401.1h old > 120h → 风控盲区 ｜可自动修复：python scripts/etf_book_tearsheet.py run
- **纸盘净值对账**（对账席）：147.2h old > 30h → 账面不可信 ｜可自动修复：需人工/需决策
- **轮报/日报**（轮报席）：newest write 314.0h ago > 40.0h → 读者看不到今天发生了什么 ｜可自动修复：需人工/需决策
- **CEO 一页纸（读者面）**（汇报席）：314.0h old > 40h → CEO 看到的是旧数 ｜可自动修复：需人工/需决策
- **作业供给（队列+银行不得同时为空）**（研究席）：no open question left; blocked on data: options_vol_premium → 补预注册问题（写进 WORK-BANK，须带判据与目标边际）——这是唯一必须人清的缺口 ｜可自动修复：需人工/需决策
- **金融资料交接（清单+差异）**（数据管道席）：diff is 640.5h old (max 168h) -- DASHENG -> FLUXGROUP: COMPLETE, 0 unexplained row(s), peer statement 765.9h old, diff 640.5h old → 读 reason：GAPS=按契约索取；peer has not spoken N h=对端沉默、本机无活可清，等对端重新出清单（禁把旧快照重算当验证） ｜可自动修复：需人工/需决策
