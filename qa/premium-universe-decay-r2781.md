# QA — 入场溢价快照缺的是数据还是判据：两层数据洞、161 名永久丢失、票面 20% 无法定价（r2781）

- 轮次：r2781（bm-c）
- 产品面：`results/etf_premium_universe_audit.json`
- 生成器：`scripts/etf_premium_universe_audit.py`
- 修复面：`scripts/etf_premium_sina.py`（批内重试 + 宇宙并集）
- 研究卡：`research/ETF_PREMIUM_UNIVERSE_DECAY.md`
- 证据截止：2026-12-11（24 张日快照 + 当日票面 + 一次现场探针）

## 问题（跑之前写死）

r2780 的冒烟红：`etf_book_premium_leak` 读到 `NO_IOPV_SNAPSHOT`。两种解释指向完全不同的动作：

1. **写入顺序**——票面那一场的快照还没落盘，面读到空，等写手落盘即自愈；
2. **数据洞**——快照已经落盘，但里面没有票面要的名字，等多久都不会有。

银行卡 `permit_value_clock_identifiability` 之外，本轮直接回答 r2780 三行里点名的下一里程碑：
「缺的是数据面还是判据面」并给出可跑补法。

## 判据（跑之前写死，脚本常量）

| 判据 | 线 |
|---|---|
| 消失名是否「市场上有」 | 名字消失那一场在 `data/daily/<prefix><code>.csv` 有该日 bar；无本地面板＝unknown，不是「没成交」 |
| 自食宇宙判词 | 板子比峰值小 ＋ 至少一次消失名过半有成交 ＋ 从未回补 → `UNIVERSE_DECAY_IS_SELF_FEEDING` |
| 合法缩减 | 板子变小但消失名当日都没成交 → `UNIVERSE_SHRANK_WITHOUT_TRADING`（停牌/退市） |
| 票面洞 | 最新快照缺的票腿逐一点名，按票面自己的金额折算占比 |

## 读数

### 第一层：写入顺序（会自愈）

- 快照写手闸：`last_ok_session=2026-12-11`，`last_ok_ts=2026-12-12T01:48:16`，来源 `sina.nav_not_iopv`
- 冒烟读到 `NO_IOPV_SNAPSHOT` 的时刻：**2026-12-12T00:06:35**
- 中间 **1 小时 42 分钟**；快照落盘后同一张面 `check` rc0（`CHECK_OK verdict=PARTIAL`）
- 结论：**等待型**，不是判据错；面的状态词是诚实的。

### 第二层：名字（不会自愈）

| 场次 | 行数 | 相对前场 | 消失名当日有成交 | 明细 |
|---|---:|---:|---:|---|
| 2026-11-20 | 1,670 | 峰值 | — | — |
| 2026-11-30 | 1,669 | −1 | 0 / 1 | 159528 未成交＝合法停牌 |
| 2026-12-08 | 1,589 | **−80** | **78 / 80** | 1 名无本地面板（158039）、1 名未成交（563280） |
| 2026-12-09 | 1,509 | **−80** | **79 / 80** | 1 名无本地面板（158072） |
| 2026-12-10/11 | 1,509 | 0 | — | 零回补 |

- 丢失合计 **161**、仍缺 **161**、回补 **0**、跌 **9.64%**；判词 **UNIVERSE_DECAY_IS_SELF_FEEDING**
- 机制根因：回退取数宇宙＝`newest_snapshot()` 的代码集；一次批次失败把 80 个名字从「今天没请求到」变成「以后永不请求」

### 票面的钱

- `TICKET-2026-12-11.json`：5 腿 / 401,918.80 元
- 缺 1 腿：**512040（价值ETF富国）80,376.60 元 = 20.00%**
- 探针（同一会话 tape，一次请求）：price 1.229 / NAV 1.2296 / nav_session 2026-12-11 → 溢价 **−0.0488%**，**−39.22 元**
- 已定价 4 腿：**190.88 元**（321,542.20 元上 0.0475%）；把探针腿算进去：**151.66 元 / 0.0377%**
- 判读：这 20% 的洞不藏入场成本，它是一笔小折价；问题是「看不见」，不是「贵」。

### 全量探针：161 个丢失名里源还打印 160 个

- 3 个批次 / 6 个请求（只读，不回写快照）：**160 / 161 仍打印 2026-12-11 tape**，可回补份额 **99.38%**
- 唯一不打印的是 **159528**——正是 11-30 那笔无成交的合法停牌名
- 判读：缩水几乎 100% 是自己的取数洞，不是市场退役；下一场取数（12-14）用并集宇宙应恢复这 160 名（本轮不预支该结果）

## 修复与验证

### 修复（`scripts/etf_premium_sina.py`）

1. `sina_board`：每批次失败重试一次（`RETRIES=1`, `RETRY_SLEEP_S=1.2`），仍失败才记洞并打印
   `board: N failed batch(es) persist after retry -> M name(s) stay missing`。
2. `universe_codes()`：宇宙＝`data/etf_premium/snap/*.csv` 全部历史代码的并集；`board_for_session`
   改用它，并打印 `fallback universe: N code(s) from K snapshot file(s), newest <session>`。
3. 历史快照**不重写**：已发布场次保留它发布时的行数与含义。

### 自检

| 腿 | 结果 |
|---|---|
| `etf_premium_sina.py selftest` | **14/14 PASS**（新增：失败一次会重读、一直失败仍是缺行不是零、宇宙并集含被最新快照丢掉的代码） |
| `etf_premium_universe_audit.py selftest` | **13/13 PASS**（计数、traded share、三判词、回补、票面钱、无面板＝unknown） |
| `etf_premium_universe_audit.py check` | rc0 `CHECK OK sessions=24 latest=2026-12-11 n=1509 max=1670 decay=161` |
| 负控：坏指纹 | rc3 `STALE snapshots moved under this face` |
| 负控：改判词 | rc1 `verdict 'UNIVERSE_STABLE' recomputes to 'UNIVERSE_DECAY_IS_SELF_FEEDING'` |
| `s6_chain_bmc --selftest` | 20/20 PASS（腿唯一 n=560） |
| 链腿实弹（`--only`） | write **1.4s** rc0 ／ check **0.8s** rc0 |

### 接线

- 链写腿：`etf_premium_universe_audit_write`（在 `etf_premium` fetch 之后，带 `--probe`）
- 链检腿：`etf_premium_universe_audit`（在 `premium_leak` check 之后）
- 冒烟腿：`etf_premium_universe_audit` selftest + check 两条（最近全量 935 腿 → 936+2 待下次全量）

## 不宣称

- 不宣称丢批次的原因（超时/限速/源端断开）：日志只证明失败后没有重试。
- 不宣称 12-11 板子「本应 1,669 行」：另有未成交与无面板的名字，真实完整度不可从本地反推。
- 探针是同一会话的另一个时刻读数，不是收盘瞬间冻结值。
- 下一场取数（12-14）才验证名字回到板上；本轮只证明「源仍打印 + 宇宙已改」。
