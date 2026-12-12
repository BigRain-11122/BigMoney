# QA 卡 — 交易日历悬崖（r2817 bm-c）

- 面：`results/exchange_calendar_cliff.json`
- 脚本：`scripts/exchange_calendar_cliff.py`
- 研究卡：`research/EXCHANGE_CALENDAR_CLIFF.md`
- 判词：**SILENT_BLINDNESS**
- 证据日：2026-12-12

## 1. 本司 QA 清单逐项

| 项 | 判据 | 实测 |
|---|---|---|
| 可跑 | `python scripts/exchange_calendar_cliff.py run` rc0 | rc0，一行摘要打印，产物落盘 |
| 自检 | `… selftest` 全绿 | **12/12 PASS**（含两条真函数断言：`expected_last_day` 越界仍返末行；沙箱探针不动日历行数） |
| 复现 | `… check` rc0 | **CHECK OK: SILENT_BLINDNESS at calendar end 2026-12-31 (8797 rows, 3 probes)** |
| 只读 | 不写共享面、零网络 | 探针 `allow_network` 未启用；沙箱面板只在 `tempfile.mkdtemp` 内；L10 腿断言跑完日历行数不变 |
| 口径印在面上 | 未测项显式 | `not_measured` 三项：上游是否已公布 2027 / 读者清单是文本扫描 / 2027 日期只引用不预测 |
| 单源 | 日历解析不在本面重写 | `load_calendar` 直接 import `exchange_calendar_audit.load_calendar` |
| 子命令白名单 | 未知词 rc2 先于写盘 | `COMMANDS` 白名单，`main()` 先判命令再分派（r2782 位置参数坑的防护） |
| 判据先冻结 | 判词在看结果前写死 | 脚本 docstring「冻结判词」段，三态 SILENT_BLINDNESS / LOUD_STOP / CALENDAR_NOT_SHORT |

## 2. 证据链（可重跑）

```
python scripts\exchange_calendar_cliff.py selftest   -> SELFTEST 12/12
python scripts\exchange_calendar_cliff.py run        -> SILENT_BLINDNESS | calendar 1990-12-19..2026-12-31 (8797 rows, 14 after today) | 2027-01-04 expected 2026-12-31 alive in_sync dead in_sync
python scripts\exchange_calendar_cliff.py check      -> CHECK OK: SILENT_BLINDNESS at calendar end 2026-12-31 (8797 rows, 3 probes)
```

## 3. 关键读数（防抄错）

| 读数 | 值 |
|---|---|
| 日历末行 | 2026-12-31 |
| 日历行数 | 8,797 |
| 今天之后剩余会话 | 14 |
| 2027-01-04 `expected_last_day` | 2026-12-31（饱和） |
| 2027-01-04 活面板 / 死面板 | in_sync / in_sync（不可分） |
| 2027-01-04 `marks last_trading_day_seen` | 2026-12-31 |
| 日历读取面 | 38 文件 · 取末行形状 20 |

## 4. 未做（如实）

1. 未进 S6 链、未进冒烟腿——本轮 `repo_write_contention` 判 CONTENTION，
   规则要求只落新增文件面，禁改共享面、禁重跑链。
2. 未修 `exchange_calendar_audit` 本体（那是共享代码面，同一原因）。修法与验收物写在
   研究卡末节。
3. 未向 WORK-BANK 登记（共享面，同一原因）。
