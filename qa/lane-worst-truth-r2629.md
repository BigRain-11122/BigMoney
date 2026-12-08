# QA — lane_worst_truth（r2629 · bm-c）

**面**：`Tools/lane_worst_truth.py`（新增入口，只读）
**产物**：`results/lane_worst_truth.bm-c.json`
**证据截止**：2026-12-08（板 as_of 2026-12-08T17:15:46）

## 1. 为什么需要这张面

`data_lane_freshness.py` 的 worst 只从 `verdict != "in_sync"` 的车道里选
（源码原位注释：「a rolling-window lane can carry nine missing calendar days by
design and still be in_sync」）。2026-12-08 的板上：

| 车道 | 判词 | 缺口（交易日） | 容差窗 |
|---|---|---|---|
| moneyflow | in_sync | **12** | 20 |
| sina_mf | in_sync | **10** | 20 |
| ah_panel | stalled | 2 | — |
| 9 条 | today_pending | 1 | — |
| etf_panel / marks / minute_feed | in_sync | 0 | — |

→ 板报 `worst=ah_panel`（**2 天**），而全表最大缺口是 **moneyflow 12 天**。

## 2. 判词

```
WORST_HID_BEHIND_TOLERANCE
  board worst     : ah_panel (2 天)
  true worst      : moneyflow (12 天)
  hidden behind   : ['moneyflow', 'sina_mf'] (合计 22 天)
  first to exhaust: moneyflow 还差 8 个交易日（12/20）
```

## 3. 为什么这是缺陷而不是「设计如此」

- 容差不是板自己的规则，是**被审计对象自己的规则**：`window_basis` 逐字写着
  「采集器自己的 no-op 规则：只有面板尾部落后超过 20 个交易日才刷新」。
  板拿它当判据，等于让采集器说「我还不用动」→ 板说「那你不算晚」
  （r1850「自检只重算自己」的姊妹面）。
- 同一天，落后 **2 天**的车道进了 worst，落后 **12 天**的进不去。读者读 worst
  会得到与事实相反的印象。
- 板自身已经算了 `days_behind: 12` 与 `missing_days: [12 个]`，只是排位那一步
  把它们排除在外——**读数有了，判词没用上**（r1108「有产无读」的同型）。

## 4. 本面不做什么

- 不改板、不重算任何车道、不替采集器决定要不要跑。
- 不宣称「moneyflow 应该现在补」——源今天实测不可用（见 §5），补数会白付。
- 不把容差判成「错」：容差有它的来源（r2498：不要付给关着的源重试）。
  本面只要求**排位不许把它当遮罩**。

## 5. 同窗实测（源可用性）

`scripts/update_moneyflow.py::fetch_one` 原路径 10 连打（600519）：

```
0-4 RemoteDisconnected / 5 KeyError / 6-9 RemoteDisconnected  →  p(served)=0.10
```

3 只票（600519/000001/510300）首轮 3/3 `RemoteDisconnected`。
→ 今天推送源对本站几乎不可用（r2575 当日测得 p≈0.20，r2594 已把这判定改
成「要 30 次尝试才准叫源关」）。**结论：缺口不是判据问题，是源问题；
但源的可用性不改变「worst 排位被容差遮住」这个板缺陷。**

## 6. 自检

`python Tools/lane_worst_truth.py selftest` → **15/15 PASS**

| 腿 | 断言 |
|---|---|
| L1 | 现状 12 天缺口被容差挡掉，判 WORST_HID |
| L1b | 真 worst 是 moneyflow 12 天 |
| L1c | 板报 worst 就是 2 天 |
| L2 | hidden 名单 = moneyflow, sina_mf |
| L2b | hidden 天数合计 22 |
| L3 | 最先耗尽 = moneyflow 余 8 天 |
| L4 | retired 的 44 天不进排位（历史不是当下欠账） |
| L5 | 负控：worst 就是最大时判 AGREE |
| L5b | 负控：hidden 为空 |
| L6 | 板没报 worst → 单列 NO_WORST，不冒充 AGREE |
| L7 | 空板 → UNADJUDICABLE（不编造） |
| L8 | 全 retired → UNADJUDICABLE |
| L9 | 无容差车道 headroom 为空（不编造） |
| L10 | 缺口同深时不许说 HID |
| L11 | 面带 evidence_cutoff 与 machine |

## 7. 复问

```
python Tools/lane_worst_truth.py check
→ CHECK OK: WORST_HID_BEHIND_TOLERANCE (board worst=ah_panel 2 天 / true worst=moneyflow 12 天 / hidden=2)
```

`check` 两条腿：①面自洽（用面自带的证人行重算判词与 hidden 名单，不等即
CHECK FAILED rc1）；②活板动过就印一行 `STALE` 且退出码不变（r2475 正法：
陈旧交给链自愈，缺陷仍算缺陷）。

## 8. 未验证（如实）

1. 只证「排位被遮住」，**没有修板**（共享面，竞争律 rc3 本轮禁改）。
2. 没有证明 20td 容差本身该不该这么设——本面只说它不该当排位遮罩。
3. `today_pending` 9 条各欠 1 天的语义未审（那是「今天还没跑」不是「停摆」）。
4. 源今天 p=0.10 是单站单时段实测，不推及他机。
