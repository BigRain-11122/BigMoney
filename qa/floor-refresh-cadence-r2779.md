# QA — 票面那个日期不是「上次重测日」：20 根网格、1 次标签前移、冻结窗 2,658 元/年（r2779）

- 轮次：r2779（bm-c）
- 产品面：`results/etf_book_floor_refresh_cadence.json`
- 生成器：`scripts/etf_book_floor_refresh_cadence.py`
- 研究卡：`research/ETF_BOOK_FLOOR_REFRESH_CADENCE.md`
- 证据截止：2026-12-11（35 张日票面 + 14 行地板台账 + 生产面 + 决策相位面）

## 问题（跑之前写死）

r2777 读 25 张票面时看到一个可疑现象：`k_now` 的 `floor_source.decision_date` 只有两个值
（2026-11-11 与 2026-12-09），11-12 到 12-08 这段一次都没变过，而规则值 `k_rule` 期间变了两次。
两种解释指向完全不同的动作：

1. **节律本来如此**——地板按周/月重测，不是按日；
2. **刷新腿断了**——票面在用一个陈旧的授权，这一个月少投的本金要算钱。

银行卡 `floor_refresh_cadence` 写死了三问：多久重测一次（C2 三选一，UNMEASURED 是合法答案）、
冻结窗少投的钱（C3）、重测时会不会一次性补回（C4）。

## 判据（跑之前写死，在银行卡里）

| 判据 | 线 |
|---|---|
| C1 | 逐票给出 `(bar, floor_source.decision_date, lag_days)`，lag 用交易日历算 |
| C2 | `CADENCE_IS_BY_DESIGN` / `REFRESH_IS_STALE` / `UNMEASURED` 三选一 |
| C3 | 冻结窗内少投本金折一年多少钱，按书本 10.35% |
| C4 | 重测时是否一次性补回（`k_now` 跳升 vs 只跟上当日 `k_rule`） |

## 读数

### C2 判词：**CADENCE_IS_BY_DESIGN**（语义层判词 `GAP_IS_A_FORWARD_LABEL`）

`decision_date` 不是「上次重测日」，是**这张许可签的那根决策 bar**；bar 到之前它是一个未来日期。
三条互相独立的证据：

| # | 证据 | 数 |
|---|---|---|
| 1 | `TICKET-2026-11-12.json` 生成于 **2026-11-13T05:57**，却带着 `decision_date=2026-12-09` | 前瞻 **19** 个交易日——一个「上次测量」字段不可能比载它的票晚 19 场 |
| 2 | 同一张 11-12 票在地板台账里有 **两行**：`decision_date` 11-11 → 12-09，`permitted_k` 与 `evidence_cutoff` **完全相同** | RELABEL **1** 次，真正的重签 **0** 次（陈旧刷新会动许可，不会只动标签） |
| 3 | 权限面生产者自述 `decision_date_source=sheet_last_decision_bar`，`decision_date_why`="官方日历排不出相位 0 的未来 bar，所以签在 sheet 自己决策的那一场" | 网格 **20** 根：台账两根锚 bar 11-11 → 12-09 相距 **20** 根，`GRID_CONFIRMED` |

结论：r2777 的「21 个交易日没重测」是把一个**前瞻网格标签**当成了陈旧印章。而且那个 21 也不对——
11-12 到 12-08 是 **18** 个日票（到 12-09 是 19 场）。

### C3 冻结窗的钱（按书本 10.35% 定价）

| 窗口 | 场数 | 平均缺口 | 平均少投本金 | 折年 |
|---|---|---|---|---|
| 冻结窗 2026-11-12 .. 2026-12-08（标签前瞻 19~1 根） | 18 | **2.5685pp** | **25,685 元** | **2,658 元/年** |
| 全样本（有 k_rule 的票） | 25 | 3.4216pp | 34,215 元 | 3,541 元/年 |
| 最新一场 2026-12-11 | 1 | 5.4493pp | 54,493 元 | 5,640 元/年 |

窗口内实际少收 = 462,330 元·日 × 10.35% / 252 = **190 元**（18 场）。年化 2,658 是「这个缺口持续一年」的价，
不是这 18 天已经损失的钱——两张数必须分开印。

### C4 重测那根 bar 补没补回来：**GAP_WIDENED**

| | k_now | k_rule | 缺口 |
|---|---|---|---|
| 2026-12-08（bar 前一场） | 0.431646 | 0.45663 | 2.4984pp |
| 2026-12-09（网格 bar） | **0.402137** | 0.45663 | **5.4493pp** |

许可**没有**跳升去追规则；它换成那一根自己的尺子值（min over path readings），而尺子这轮走低，
缺口反而走宽 **+2.9509pp**。所以「等下一次重测就补回来」是错的：这个少投是**持续的帽**，不是**时间的滞后**。

## 自检与实弹

| 项 | 结果 |
|---|---|
| `--selftest` | **23/23 PASS**（日历会话数、前瞻符号、RELABEL vs REISSUE、网格三态、帽的单边性、均值×CAGR 而非求和、标签不是钱的输入、走宽/收窄各自命名、冻结窗由数据派生、无 k_rule 票计数拒绝、缺件 UNMEASURED、off-calendar 不编会话） |
| `run` | rc0，`GAP_IS_A_FORWARD_LABEL :: CADENCE_IS_BY_DESIGN` |
| `check` | `CHECK_OK GAP_IS_A_FORWARD_LABEL grid=20/20 relabel=1 frozen=18/2.5685pp` rc0 |
| 链腿 | 新登记 **etf_book_floor_refresh_cadence**（排在 order / size_rulers / floor_ledger / production / next_decision 之后），实弹 **0.2s rc0**；链 `--selftest` **20/20 PASS** |
| 冒烟腿 | 新登记「the floor label re-derives GAP_IS_A_FORWARD_LABEL off the tickets」（最近一次全量是 935 腿，本轮加一条 → 936；本轮未跑全量） |
| 银行卡 | `floor_refresh_cadence` queued → **answered**；新 open 卡 `permit_value_clock_identifiability`；`work_bank_supply_truth` 重建后 `--verify` **rc0**（39 项 / answered 36 / stranded 0） |
| 守卫 | attrition **CLEAN**（4 账本·3 处历史缩行 healed）· pool_dualrun **ZERO-DRIFT**（751·streak 51）· compute_audit rc0 `FLAG:pool_starvation,supply_floor`（既有日历债）· py_watermark **py_low_board_clear** |

## 自捕（本轮自己抓到的）

1. **`decision_date` 语义差点第二次读错**：第一版按「上次重测日」直接算 lag，得到 11-12 票超前 19 天这种不可能的数；
   继续查才发现它是前瞻标签。修法不是放宽，而是把三条历史证据单列成 `evidence_for_semantics`，让判词可审计。
2. **`RELABEL` 与 `REISSUE` 一开始被合并**：自检 L3b 用「同一张票、标签相同、许可不同」当反例，当场把两者拆开
   （r2603：七条带是一条）。
3. **网格「更短」与「跳过」被当成一个词**：自检 L4b 原期望 13 根 = SKIPPED，实际这是「比名义更短」，
   跳过必须是**更长**（22 根）。补了 `GRID_SHORTER_THAN_NOMINAL` 这一态并钉死。
4. **卡片自己的「21 个交易日」不成立**：该区间是 18 张日票 / 到标签 19 场。已在本卡改正，不沿用卡上的数。

## 不宣称

- 不重测地板、不改权限面、不改任何仓位（r1852：生产者已声明的事，读者不再判一遍）。
- 不宣称 `k_rule` 是正确尺寸；少投的钱按书本**平均**收益定价，不是已实现损失，钱停在现金腿、未计融资成本。
- 不是信号、不是建议。
