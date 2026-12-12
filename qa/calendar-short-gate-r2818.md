# QA 卡 — 日历短了，门会不会说「我不能判」（r2818 bm-c）

- 面：`results/data_lag_audit.json`（`calendar_too_short` 分支）+ `results/exchange_calendar_cliff.json`（判词翻转）
- 脚本：`scripts/exchange_calendar_audit.py`、`scripts/exchange_calendar_cliff.py`、`scripts/update_zt_pool.py`
- 研究卡：`research/EXCHANGE_CALENDAR_CLIFF.md`（末节「修复回执 r2818」）
- 判词：**LOUD_STOP**（r2817 的 SILENT_BLINDNESS 是修前读数，判词翻转本身就是验收物）
- 证据日：2026-12-12（日历 1990-12-19..2026-12-31 · 8,797 行）

## 1. 本司 QA 清单逐项

| 项 | 判据 | 实测 |
|---|---|---|
| 可跑 | `python scripts\exchange_calendar_audit.py run` rc0 | rc0 · `in_sync` · expected 2026-12-11 · active 1719/1725 · missing none（今天零行为变化） |
| 自检 | 两个脚本 selftest 全绿 | audit **18/18 PASS**（新增 L14–L18）；cliff **13/13 PASS**（L9 改钉越界、新增 L13 修后句子） |
| 复现 | `python scripts\exchange_calendar_cliff.py check` rc0 | **CHECK OK: LOUD_STOP at calendar end 2026-12-31 (8797 rows, 3 probes)** |
| 判词翻转 | 同一沙箱、同一探针日，修前 vs 修后 | 2027-01-04 活面板 in_sync→**calendar_too_short**、死面板 in_sync→**calendar_too_short**、面判词 SILENT_BLINDNESS→**LOUD_STOP** |
| 出口 | 「不能判」必须非零 | `main()`：`calendar_too_short` → rc1（与 `panel_gap` 同级，禁静默） |
| 票据面 | 不许把「不能判」印成 current | `ticket_feed_status` → status **unjudgeable** + 句子含 "cannot be judged"（L18 钉住） |
| 抓取侧 | 拒收到不了 today+30 天的列表 | `assert_calendar_covers` 抛 `ShortCalendarError(last_day=2026-12-31, needed_day=2027-01-11)`（L17 钉住） |
| 防网络环 | 已知短源不许每轮联网 | 抓取戳写 `short: true` + last_day/needed_day；`needs_fetch` 在 TTL 6h 内直接 False |
| 消费者兼容 | 10 个调用面全有 None 分支 | 逐个读过：cb_dual_low / ceo_live_usage / daily_report / data_lane_freshness / etf_book_swap_freshness / etf_book_year_gate / lane_lag_unit_guard / update_lhb_inst / update_zt_pool / 审计器自身 |
| 单源 | 日历解析不在新面重写 | 全部 `import exchange_calendar_audit` |
| 口径印在面上 | 未测项显式 | 日历本体未延长 / 上游是否已公布 2027 未发请求验证 / 读者清单仍是文本扫描 |

## 2. 证据链（可重跑）

```
python scripts\exchange_calendar_audit.py selftest   -> selftest: PASS (18 legs)
python scripts\exchange_calendar_audit.py run --no-network -> data_lag_audit: in_sync | calendar 1990-12-19..2026-12-31 (8797d) | expected 2026-12-11 | active 1719/1725 syms | missing none
python scripts\exchange_calendar_cliff.py selftest   -> SELFTEST 13/13
python scripts\exchange_calendar_cliff.py run        -> LOUD_STOP | calendar 1990-12-19..2026-12-31 (8797 rows, 14 after today) | 2027-01-04 expected None alive calendar_too_short dead calendar_too_short
python scripts\exchange_calendar_cliff.py check      -> CHECK OK: LOUD_STOP at calendar end 2026-12-31 (8797 rows, 3 probes)
python scripts\update_zt_pool.py selftest            -> selftest: all guard cases PASS
python scripts\data_lane_freshness.py selftest       -> selftest: 48/48 PASS
python scripts\lane_lag_unit_guard.py selftest       -> selftest: 28/28 OK
python scripts\cb_dual_low.py selftest               -> cb_dual_low selftest 13/13
python scripts\etf_book_swap_freshness.py selftest   -> 34/34 PASS
```

## 3. 关键读数（防抄错）

| 读数 | 值 |
|---|---|
| 日历末行 / 行数 | 2026-12-31 / 8,797 |
| 今天之后剩余会话 | 14 |
| shortfall 口径 | 末行之后到今天的**工作日**数（周末不算；未公布的假日算「不知道」） |
| 2027-01-04 的 shortfall | 2（01-01 周五、01-04 周一） |
| 2027-01-04 `expected_last_day` | **None**（r2817 为 2026-12-31） |
| 2027-01-04 活/死面板 | calendar_too_short / calendar_too_short（同词，但词义是「不能判」） |
| 抓取侧拒绝样本 | last=2026-12-31 · needed=2027-01-11 · rows=2 |

## 4. 同窗修红（不是本改动引入）

`scripts/lane_lag_unit_guard.py` 的 D6 两腿原断言「盘中面板必须落后」（`calendar_lag_days > trading_days_missing`），repo 车道在 2026-12-11 追平后 0>0 必红。改钉不变量：weekday lag ≥ 官方会话 lag，且分类必须由行内自己的数字（`classify(board_red, honest_state)`）重算得出。复跑 **28/28 OK**。

## 5. 未做（如实）

1. **日历本体没有延长**：上游是一年一公布，2027 未公布是事实。门现在会在 2027-01-04 以 rc1 喊，这是设计意图，不是残留缺陷。
2. 冒烟腿（`smoke_test.py`）已改为接受 `calendar_too_short`（expected 必须为 None 且带 `calendar_shortfall.last_published_day`），全量重跑结果见本轮轮报告。
3. 未进 S6 链腿（本轮 `repo_write_contention` = rc0 CLEAN，可改共享面，但 10 分钟窗优先产品面；接线留下一轮）。
4. 未向 WORK-BANK 登记、未改 POOL.json（写手制）。
