# 策略试验场状态（bench hub）

updated 2026-12-20T20:45:18+08:00 | 细胞数 43

| id | 状态 | 判决 | 最近跑 | 秒 | 问题 |
|---|---|---|---|---|---|
| fut_trend | done | tsmom=NO_EDGE, ma_cross=NO_EDGE_REPACKAGES_BETA, donchian=NO_EDGE, reversal=NO_EDGE, xs_mom=NO_EDGE | 2026-11-22T23:10:08+08:00 | 4.8 | 在已有真实日线的10个期货品种（股指4+国债3+商品3）上，5种经典风格里有没有哪一种值得单独开一条线？ |
| bond_curve | done | T-TF:zrev=NO_EDGE, T-TF:trend=NO_EDGE, T-TS:zrev=NO_EDGE, T-TS:trend=NO_EDGE, TF-TS:zrev=NO_EDGE, TF-TS:trend=NO_EDGE | 2026-11-22T23:10:26+08:00 | 2.8 | T/TF/TS 三对价差上，反转或趋势有没有净后仍为正的收成？ |
| astock_lowvol | done | verdict=NO_EDGE, H5_excess_ge_2pp=False, ann_pct=6.12, excess_pp=0.93, excess_t=0.45 | 2026-11-22T22:20:29+08:00 | 172 | A股IC表里最干净的因子（低波动）用宽篮子、20日换手、10bp/边成本做，扣费后能不能跑赢同池等权2pp以上？ |
| bond_defensive | done | NO_EDGE | 2026-11-22T23:10:28+08:00 | 2.3 | 把 T/TF/TS 当作防守腿（6%波动目标、周频再打、1.5bp/边），是不是比现金（GC001 1.38%）更好的防 |
| revalidate | done | ALL_HOLD | 2026-12-13T13:51:22+08:00 | 82.6 | 新 bar 落地后，已发布的判决会不会翻转？翻转就是警报。 |
| idx_fut_basis_reuse | done | kind=reuse, IC_net_carry_pp=4.15, IM_net_carry_pp=5.89, IF_net_carry_pp=0.74, IH_net_carry_pp=1.74, booked=IC/IF/IM admi | — | — | IC/IF/IH/IM 的贴水是不是一项可下注的收成？ |
| cb_dual_low_reuse | done | verdict=NO_EDGE, ann_pct=7.64, vs_equal_weight_pp=0.83 | — | — | 转债双低轮动是否值得投产？ |
| astock_resid_industry_reuse | done | verdict=ONE_YEAR_STORY, ann_pct=3.76, ex_best_year_pct=0.14 | — | — | 行业内残差反转是不是一条能单独下注的腿？ |
| basis_capacity | done | verdict=CAPACITY_OK_AND_SIZED, IC_multiple=1754.5, IM_multiple=2577.5, total_multiple=4332.0, annual_cny_if_10m_each_leg | 2026-11-22T23:19:09+08:00 | 3 | IC/IM 的贴水在 1% ADV / 5% OI 两条硬规则下能装多大资金，10M 下年收多少？ |
| basis_timing_size | done | verdict=GO, IC_weighted=10.09, IC_always_on=2.73, IM_weighted=9.3, IM_always_on=5.63 | 2026-11-22T23:34:59+08:00 | 2 | 贴水窄的时候把仓位降下来，能不能比常驻持有多吃 1pp 以上、且回撤不更差？ |
| repo_ladder | done | GC001=BASELINE_REFERENCE, GC003=NO_EDGE, GC004=NO_EDGE, GC007=NO_EDGE, GC014=NO_EDGE, GC028=NO_EDGE, GC091=NO_EDGE, GC18 | 2026-11-23T09:39:11+08:00 | 13.4 | 在已有11个逆回购期限（GC 1/3/4/7/14/28/91/182 + R 1/3/7）上，锁长期限扣掉佣金与闲置日 |
| cb_floor | done | CLOSED_AT_POWER | 2026-11-23T09:59:42+08:00 | 105.1 | 只做「收盘价<=105 且纯债溢价>=0」的债底券、等权、每 5 个交易日重打、扣佣金后，能不能比同口径全池等权多赚 > |
| pair_index_60d | done | NO_EDGE | 2026-11-24T21:24:50+08:00 | 1.3 | 四个股指期货之间做横截面强弱对冲（多最强、空最弱，60日排序），扣费后有没有净收成？ |
| pair_all10_60d | done | NO_EDGE | 2026-11-24T21:25:19+08:00 | 1.5 | 十个品种一起做横截面强弱（多前2、空后2，60日），净后是否为正？ |
| pair_commodity_60d | done | NO_EDGE | 2026-11-24T21:25:26+08:00 | 1.3 | 商品三品种（金/螺纹/原油）横截面强弱对冲，净后有没有收成？ |
| trend_single_IC_long | done | NO_EDGE | 2026-11-24T21:25:34+08:00 | 1.1 | 单做中证500期货的均线趋势（只做多、50/200），净后与买入持有比有没有超额？ |
| trend_single_AU_long | done | NO_EDGE | 2026-11-24T21:25:43+08:00 | 1.2 | 黄金期货单品种均线趋势（只做多），净后是否跑赢买入持有？ |
| trend_single_T_long | done | NO_EDGE | 2026-11-24T21:25:51+08:00 | 1.2 | 十年国债期货单品种趋势（只做多），净后是否跑赢持有？ |
| reversal_index_5d | done | NO_EDGE | 2026-11-24T21:25:59+08:00 | 1.4 | 股指期货五日反转（多跌得多的、空涨得多的），净后有没有收成？ |
| robust_ma_index | done | UNSTABLE_ACROSS_PARAMS | 2026-11-24T21:27:02+08:00 | 2.1 | 股指期货趋势的符号在 20/50、50/100、50/200 三组均线下是否稳定？ |
| robust_tsmom_commodity | done | UNSTABLE_ACROSS_PARAMS | 2026-11-24T21:27:12+08:00 | 2.1 | 商品趋势的符号在 60/120/250 日回看下是否稳定？ |
| robust_donchian_index | done | UNSTABLE_ACROSS_PARAMS | 2026-11-24T21:27:22+08:00 | 2.1 | 股指期货唐奇安通道的负结论在三组通道参数下是否稳定（负得稳才叫判死）？ |
| census_index_futures | done | CENSUS_UNPOWERED | 2026-11-24T21:29:06+08:00 | 6.7 | 四个股指期货上，趋势规则×窗口×多空共 20 种组合的整片地形：有几条是功效够的正边，还是整片噪声？ |
| census_commodity | done | CENSUS_SIGN_MIXED | 2026-11-24T21:29:18+08:00 | 5.9 | 金/螺纹/原油上，趋势规则×窗口×多空 14 种组合的整片地形：有没有稳定正边？ |
| basis_timing_perm | done | verdict=SIGNIFICANT, IC_pp=7.36, IM_pp=3.64, p=0.0, draws=5000 | 2026-11-24T21:40:00+08:00 | 1.7 | 按分位定仓比常驻多出的 7.4/3.6pp 是真实对齐还是权重自相关？ |
| census_bond_futures | done | CENSUS_LEANS_POSITIVE | 2026-11-24T21:33:19+08:00 | 5.0 | 国债期货（T/TF/TS）只做多的趋势地形：5 种组合里有没有功效够的正边？ |
| pair_bond_curve_60d | done | NO_EDGE | 2026-11-24T21:38:47+08:00 | 1.0 | 国债期货 T/TF/TS 横截面强弱（60日，多最强空最弱），净后有没有收成？ |
| trend_single_RB_long | done | NO_EDGE | 2026-11-24T21:38:47+08:00 | 1.1 | 螺纹钢单品种均线趋势（只做多），净后与买入持有比有无超额？ |
| trend_single_SC_long | done | NO_EDGE | 2026-11-24T21:38:47+08:00 | 0.9 | 原油期货单品种均线趋势（只做多），净后是否有超额？ |
| reversal_commodity_5d | done | NO_EDGE | 2026-11-24T21:38:47+08:00 | 1.2 | 商品三品种五日反转（多跌空涨），净后有无收成？ |
| paper_basis_timing | done | TRACKING | 2026-11-24T21:43:53+08:00 | 0.9 | 唯一过判的基差定仓位线，每天按冻结规则记一次仓与盈亏：累计 carry 是否持续为正？ |
| basis_timing_funding_impact | done | ANSWERED_ELSEWHERE_BY_IDX_FUT_BASIS_FUNDING_GAP | 2026-11-30T07:37:15+08:00 | 0.8 | 基差择时 GO（IC 加权 10.09pp vs 常开 2.73pp，1.5 bp/边，见 results/bench_ |
| minute_intraday_momentum_payoff | done | NO_EDGE_AFTER_COST | 2026-12-03T18:34:26+08:00 | 0.0 | 分钟块收益在 A 股宽基 ETF 上是显著正自相关（30 分钟 corr=+0.101 t=4.18；60 分钟 +0. |
| minute_intraday_reversal | done | NO_EDGE_AFTER_COST | — | — | 分钟级日内反转（A股/ETF）：块间方向取反后，扣往返成本是否还有收成？ |
| fut_trend_volfilter | done | FILTER_NO_EFFECT | 2026-12-09T04:35:20+08:00 | — | 十个期货品种上的 50/200 均线趋势，在波动爬升时关掉仓位（组合风险代理进入近 250 日 80 分位以上即平仓）， |
| dca_calendar_day_sensitivity | done | DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER | 2026-12-11T15:14:11+08:00 | 0.7 | 护栏一规定注资在「每月首个交易日」。读者实际发薪日不一定是那天：把同一笔月度注资改到月内第 5/10/15/20 个交易 |
| execution_line_1pct_vs_5pct | done | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | 2026-12-11T20:34:10+08:00 | 0.6 | 两把参与率尺子同时挂在墙上：容量前沿按 1% ADV 记（CAP_BASE=0.01），交付卡与银行容量卡按 5% AD |
| factor_family_saturation | done | SIX_FACES_IS_FINAL | 2026-12-11T22:34:10+08:00 | 0.6 | r2773 证明风险/分布族已经饱和（加 return_skew 反而 -2.33pp、最差年 -14.1pp）。同一个 |
| universe_liquidity_gate_width | done | GATE_WIDTH_IS_NOT_THE_SOURCE | 2026-12-11T23:14:10+08:00 | 0.6 | 打分面已定稿（r2774：四族全败，六面终稿）。下一个来源是宇宙宽度：把流动性闸从 20 日均额 ≥2,000 万降到  |
| k_rule_vs_ticket_gap_money | done | GAP_IS_CALIBER | 2026-12-11T23:54:10+08:00 | 0.6 | 开盘前七问门的 order_base 一项到今天仍写 UNMEASURED：没有已执行账户可定基，仓位从规则值来。可票面 |
| floor_refresh_cadence | done | GAP_IS_A_FORWARD_LABEL | 2026-12-12T00:34:10+08:00 | 0.6 | r2777 读 25 张票面时看到一件事：`k_now` 的 `floor_source.decision_date`  |
| permit_value_clock_identifiability | blocked | — | 2026-12-12T01:54:12+08:00 | 2.9 | r2779 把标签那一层解掉之后，还剩第三根时钟没定性：permitted_k 这根值自己在 25 个交易日里换过 4  |
| premium_universe_restore_check | blocked | — | 2026-12-12T03:14:10+08:00 | 0.6 | 并集宇宙上线后的第一场取数（2026-12-14，周一），160 个可回补名真正回到板子上的有几个？如果少了，逐名归因是 |

## 队列规则

- 每 20 分钟一次静默 tick，只跑第一条 pending；队列空则毫秒退出。
- 新格必须先写脚本 + 在 BENCH-QUEUE.json 登记（问题、判据、数据车道、时限）。
- 判负的格子保留脚本与结果，不删；重开要新 id，禁改旧结论。
- 判据在跑之前写死在脚本顶部；改判据要留痕。
