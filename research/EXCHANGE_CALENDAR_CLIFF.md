# 交易日历悬崖：官方日历走到最后一根之后，验活的门还能看见什么

面：`results/exchange_calendar_cliff.json`（脚本 `scripts/exchange_calendar_cliff.py`，r2817 bm-c）
判词：**SILENT_BLINDNESS**（r2817 修前读数）→ **LOUD_STOP**（r2818 修复后，见末节「修复回执」）
证据日：2026-12-12 · 日历 1990-12-19..**2026-12-31**（8,797 行）· 抓取戳 2026-12-12T15:16:45（上游 8,797 行，与产物行数一致）

## 一句话

日历止于 **2026-12-31**，而全仓验活用的那个函数 `exchange_calendar_audit.expected_last_day()`
**没有越界分支**——2027-01-04 来问，它照样答 `2026-12-31`。实测：一份尾巴推进到 2027-01-04
的活面板，和一份死在 2026-12-31 的死面板，在 2027 第一个会话读出**同一个 `in_sync`、同样
`missing=none`**。从 2027-01-01 起，那个专门用来发现「源断了」的门，分不清源是不是断了，
而且它不会说自己不知道。

## 三段读数

### 1. 覆盖（事实）

| 项 | 读数 |
|---|---|
| 日历末行 | 2026-12-31 |
| 今天之后还剩的会话 | 14 |
| 抓取戳行数 / 产物行数 | 8,797 / 8,797（一致） |
| 上游 | `akshare.tool_trade_date_hist_sina`（一年一公布） |
| 下一次重排 | 日历内排不出；投影 **2027-01-07**，还差 4 个会话（`covered 14 / needed 18`） |

重抓一次拿回来的还是同一批 8,797 行——上游是「公布制」，不是「滚动制」。所以这不是
「数据源坏了」，是**数据源本来就到这里为止**。

### 2. 读数面（静态扫描，启发式）

`scripts/` + `Tools/` 里提到 `exchange_calendar` 的 **38** 个文件：

- 会员判定形状（`d in days` / `.isin(` / `set(cal)`）：**28**
- 取末行形状（`days[-1]` / `expected_last_day(`）：**20**
- 取位置形状（`bisect` / `.index(`）：**2**

口径须打印在脸上：这是文本扫描不是证明——docstring 里提一句日历，和真的读它，被算成同一类；
计数里还包含审计器本身与本面自己。

### 3. 越界实测（沙箱，零网络，零共享面写）

用**真函数**在真日历上问，面板造在临时目录：

| 观测日 | `expected_last_day` | 活面板（尾=观测日） | 死面板（尾=2026-12-31） | 同判词？ |
|---|---|---|---|---|
| 2026-12-31 | 2026-12-31 | in_sync · missing none | in_sync · missing none | 是（当天是应当的） |
| **2027-01-04** | **2026-12-31** | in_sync · missing none | in_sync · missing none | **是（不该是）** |
| **2027-01-05** | **2026-12-31** | in_sync · missing none | in_sync · missing none | **是（不该是）** |

第二见证：`marks_coverage.classify(days, marks, now=2027-01-04)` 仍报
`last_trading_day_seen = 2026-12-31`，产出表里**没有一行的日期属 2027**——它的
`days = [d for d in calendar if d <= today]` 结构性地进不了新的一年。

## 这件事为什么值钱

- 这不是「某个面算错了」，是**所有面共用的那把尺子没有底**。尺子量不到的地方，
  每个面都自动读成「没事」。
- 断供最贵的那一天恰好是元旦后第一个交易日：长假回来后源有没有活、面板有没有跟上，
  本该第一天就知道；按现在的写法，要等到有人手工去数 2027 的 bar 才会发现。
- 修法不是「把 2027 写进日历」（那是把投影冒充事实），是让门**能说自己不知道**：
  `expected_last_day` 在 `now > days[-1] + slack` 时返回 `None`，并在打印面上升级成
  `CALENDAR_TOO_SHORT`。抓取侧同一时刻要拒收「抓回来的列表没有越过今天 + N 天」。

## 未测 / 边界（如实）

1. **上游有没有已经公布 2027**：本面全程离线，只读本地产物与抓取戳，没发请求。
   若上游已经公布而本地没有，那是抓取腿的问题；若上游没公布，那就是等公告——两种
   都需要门先会喊。
2. **读者清单是文本扫描**，不是证明：false positive（docstring 提及）与 false negative
   （读的是别的日历文件）都在。
3. **本面不预测 2027 的会话**：`next_decision` 的 2027-01-07 是「工作日减已公布休市」的
   算术，投影只会后移不会提前，本面只引用不重算。
4. **没进 S6 链、没进冒烟**（本轮 `repo_write_contention` = CONTENTION，只落新增文件面，
   禁改共享面/禁重跑链）。接腿是下一轮的事。

## 下一步（最小件）

1. `exchange_calendar_audit.expected_last_day` 加越界分支 + 自检腿（正反两面：界限内照旧返末行、
   界限外返 None 并让 `verdict` 升级）。
2. `exchange_calendar_audit.fetch_official` 拒收「没有越过今天 + 30 天」的列表，并在抓取戳里
   写 `short: true`。
3. 上面两条落地后，本面的判词应从 `SILENT_BLINDNESS` 退回 `LOUD_STOP`——**判词变好本身
   就是验收物**。

## 修复回执（r2818 bm-c · 判词已翻转）

### 改了什么

`scripts/exchange_calendar_audit.py`：

- `calendar_shortfall(days, now)`（新，纯函数）：日历末行之后到今天的**工作日**数。周末不算短
  （否则每周一早上都会误报一次），未公布的假日算「不知道」——这正是诚实的那一侧。
- `expected_last_day`：shortfall>0 时返回 **None**（原来返回末行，把时间冻住）。全仓 10 个
  调用面逐个读过，**都已有 None 分支**（unknown / cannot judge），所以这是兼容的诚实解。
- `audit()`：shortfall>0 → 判词 **`calendar_too_short`**。原来落进 `in_sync` 的空面分支——
  沉默的洞就在那一行。
- `ticket_feed_status`：`calendar_too_short` → status **`unjudgeable`**，不再冒充 `current`。
- 抓取侧：`assert_calendar_covers` 拒收「到不了 today+30 天」的列表（`ShortCalendarError`
  带 `last_day` / `needed_day`）；`refresh` 把 `short: true` 写进抓取戳；`needs_fetch` 认这个戳
  （TTL 6h）——否则一年一公布的上游会在 12 月变成每 10 分钟一次的联网循环。
- `main()`：`calendar_too_short` → **rc1**（与 `panel_gap` 同级，禁静默）。

`scripts/update_zt_pool.py`（读者面）：官方日历存在但 `expected` 为 None 时返回 `[]`，不再回落到
本机 bar 副本（`get_dates` 的二次回落同修）——那是 r1279 的 E136 缺陷换了一顶帽子。

### 判词翻转（验收物）

| 版本 | 2027-01-04 活面板 | 死面板 | 面判词 |
|---|---|---|---|
| r2817 | in_sync | in_sync | SILENT_BLINDNESS |
| **r2818** | **calendar_too_short** | **calendar_too_short** | **LOUD_STOP** |

两个面板仍然读同一个词——但那个词现在是「我不能判」，不是「没事」。门没有变聪明，它只是不再撒谎。

### 自检

- `exchange_calendar_audit selftest` **18/18 PASS**（新增 L14 界内不变 / L15 越界双面同读
  `calendar_too_short` 且句子含 "not `in_sync`" / L16 周末不算短 / L17 短列表拒收带 needed_day /
  L18 票据词 unjudgeable）
- `exchange_calendar_cliff selftest` **13/13 PASS**（L9 改钉越界返 None + 判词 calendar_too_short；
  新增 L13 修后句子必须含「I cannot judge」）
- `exchange_calendar_cliff run` → **LOUD_STOP** · `check` → **CHECK OK**
- `data_lane_freshness` 48/48 · `lane_lag_unit_guard` 28/28 · `cb_dual_low` 13/13 ·
  `etf_book_swap_freshness` 34/34
- 今日实跑 `exchange_calendar_audit run` = `in_sync`（日历覆盖到今天，零行为变化）

### 同窗修红（不是本改动引入）

`lane_lag_unit_guard` 的 D6 两腿原断言要求「盘中面板必须落后」（`calendar_lag_days >
trading_days_missing`）——repo 车道在 2026-12-11 追平那天 0>0 必红。改钉不变量：weekday lag ≥
官方会话 lag，且分类必须由行内自己的数字重算得出。

### 仍未做

1. 日历本体没有延长（上游未公布 2027 是事实，不是本的活）；门现在会在 2027-01-04 rc1 喊。
2. 未进 S6 链腿、未向 WORK-BANK 登记（下一轮接线）。

