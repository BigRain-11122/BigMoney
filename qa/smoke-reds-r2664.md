# r2665 QA — 冒烟 8 红逐条处置：4 条愈合、1 条判据修好、3 条等上游

日期：2026-12-09 18:0x ｜ 机器：bm-c ｜ 轮号：2664（承接死会话遗留的同轮批；本文件是本轮的收口记录）

## 一、背景：2664 批是另一个执行体写完、未上链的一批

- 盘上 4 个代码面（`regime_cap_vs_book.py` / `regime_cap_compliance_cost.py` /
  `live_book_day_words.py` / `live_usage_day_words.py`）与 `qa/regime-cap-axis-r2664.md`
  是 17:2x-17:30 由**已死的会话**写成的（启动冒烟的 `pythonw` 父进程已 DEAD，
  冒烟子进程 pid 35104 独自跑完）。轮首工作树脏、`git status` 里这些面全部未提交。
- 按 r2480（「树上有一件绿面没上链，先用自己的判据给它定生死」）逐面自检：
  `regime_cap_vs_book --selftest` **56/56**、`regime_cap_compliance_cost selftest` **22/22** +
  `check ok`、`live_book_day_words --selftest` **46/46**、`live_usage_day_words --selftest` **41/41**；
  两张读者面 `check` 均 rc0（CEO 页 188 处日期逐句对上 142 条规则）。
  → 四条全绿，本轮认领并上链，不重写。

## 二、冒烟结果（889 legs / 881 pass / 8 fail，2026-12-09T17:52:22）

| # | 红腿 | 根因 | 处置 |
| --- | --- | --- | --- |
| 1 | `etf_book_year_gate (published verdicts re-derived)` exit=2 | 闸面板尾 bar = 2026-12-08，官方日历已期望 2026-12-09（`data/daily/sh510300.csv` 尾行 2026-12-08；12-09 的 bar 还没落） | **等上游**：重跑治不好（面板本身就是 12-08），不改任何判据 |
| 2-4 | `swap section freshness` / `sheet swap-section freshness` / `stale swap leg says who can move it` (exit=2, waiting=3 own_producer_stale=7) | `etf_book_swap_freshness` 重跑 rc3：10 条腿全部重发 2026-12-08，因为它们的输入票面 `TICKET-2026-12-08.json` 就是 12-08——**写手正确重发它的输入**，不是故障 | **等上游**：票面/bar 未到 12-09，支付输入写手而不是这条腿 |
| 5 | `etf_book_day_delta (published verdict still re-derives)` exit=1 STALE | `LIVE-BOOK-20261208.json` 15:53 被重写过，派生面还钉在旧快照 | **已愈合**：重跑 `etf_book_day_delta.py run` → 1551→1552 bar，`check` rc0（DATA_ADVANCED） |
| 6 | `book_mix_resid_placebo (upstream unmoved)` exit=3 STALE | resid 序列在相同 cutoff 下移动 | **已愈合**：重跑 `book_mix_resid_placebo.py run`，verdict 不变 `MIX_GAIN_IS_ARITHMETIC`（p=0.847），`check` rc0 |
| 7 | `etf_book_year_gate_vote (census still re-derives)` exit=1 CHECK_FAIL 5 fields | 上游判决面重算后 5 个字段漂移 | **已愈合**：重跑 `etf_book_year_gate_vote.py run`，`--check` rc0（153 readings / 42 books） |
| 8 | `the page names the board session the premium section never captured` — page does not print the board hole | `board_gap().missing` 现在是 3 个（含**今天 12-09**，17:5x 已过 15:30 采集宽限），而页面是 12-08 的一页纸，写于 12-09 收盘前，只印了 2 个历史洞 | **判据修好**（见下） |

## 三、第 8 条的修法（`smoke_test.py`，最小改动）

- 缺陷：这条腿拿「现在」的生产者读数去核「某一天的一页纸」。每天收盘后过了采集宽限，
  今天这一场就进 `missing`，页面（前一天写的）必然印不出它 → 这条红每天傍晚必亮、
  只有等次日新页面才自愈（r2475 族：一条永远不说 STALE 的红，链永远治不好它）。
- 正法：文档页只对**它自己定价日及之前**的洞负责——
  `_misshist54 = [d for d in missing if d <= latest.json.generated_for_date]`；
  历史洞为空且当日确有未采会话时，不判红（那是采集器的活，下一份页面会印）。
- 实测：`bar=2026-12-08 · missing=[11-09, 11-23, 12-09] · hist=[11-09, 11-23]` →
  页面「曾经漏过 2 个交易日：2026-11-09、2026-11-23」+「重跑也拍不回来」全部命中，腿判空；
  `python -m py_compile smoke_test.py` rc0。
- 边界（如实）：页面「下一次抓取：2026-12-09（现在就能抓）」这句在 17:5x 已经过期
  （过了宽限就抓不回来），而页面无法重生（生成器正确拒绝为没有定价的日期写页）。
  这一句的失效窗口归数据面告警，本轮不改页面、不改生成器的幂等保护。

## 四、复跑计划

r2664b 冒烟以分离启动器重起，结果由下一轮采信（`Tools/smoke_reuse_probe.py` 判语）。
预期剩余红 = 第 1 条 + 第 2-4 条（共 4 条，全部为 12-09 上游数据未到的等待态）。
