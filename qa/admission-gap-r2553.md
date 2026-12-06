# QA — etf_book_admission_gap (r2553 bm-c)

**判词 `NONE_PASSES_THE_FIRST_DOOR` · 4 本候选 · 证据 cutoff 2026-12-04**

## 一、本件交付什么

`scripts/etf_book_admission_gap.py` + `results/etf_book_admission_gap.json` + `research/ETF_BOOK_ADMISSION_GAP.md`。

四份回执（供给日历 / 选举尺子相位 / 容量前沿 / 宽度×波动取舍）各自只回答一扇门，单位各不相同
（年、元、pp 回撤），读者要同时捧四张纸才能看出这三扇门是**一条链**。本面是纯汇总：每个数字都抄自
它旁边点名的那份回执并带那份回执自己的日期，本面不重新定价、不动线、不判任何候选准入。

产出的是顺序：`year_axis → capacity_floor → risk_at_floor`，每本候选的**第一扇关着的门**才是要动的那扇。

## 二、验证（全部在本轮实跑）

| 腿 | 命令 | 结果 |
|---|---|---|
| 离线自检 | `python scripts/etf_book_admission_gap.py selftest` | **28/28 PASS** |
| 生成 | `... run` | rc0，写名 `results/etf_book_admission_gap.json` + `research/ETF_BOOK_ADMISSION_GAP.md` |
| 复检 | `... check` | **OK verdict=NONE_PASSES_THE_FIRST_DOOR candidates=4 rows_re-derive_from_receipts**（0.1s） |
| 抓假（判词被手改） | 把面里 `verdict` 改成 `PATHS_OPEN` 后 `check` | **CHECK_FAILED: re-derivation differs on verdict**（rc1）→ 重跑恢复 rc0 |
| 抓旧（输入被换） | 把面里 `inputs.supply_candidates.sha256` 改成 64 个 0 后 `check` | **STALE: inputs moved since this face was written (supply_candidates)**（rc1）→ 重跑恢复 rc0 |

最后两腿是故意的：r1850 的判例是「一个永远不说 STALE 的红，链永远治不好它」，所以本项目在写面时
就把两条失败路径各实跑一次，证明它们会说话，而不是靠读代码相信。

## 三、自捕（本轮自己抓到并修掉）

1. **把一整本书族的容量信封套到另一本书上**——首版给 4 本候选一律印「SHUT 69.0%」，其中包括
   `all_classes_published`，而供给日历自己写着这本书的 `C1_capacity` **从未检查过**。这是拿别人的信封
   给这本书定价。已改为：日历说没检查 → 容量门印 `UNKNOWN`（附一句「不借别人信封」），它后面的风控门
   印 `NOT_REACHED`——**走不到的门不是没过的门**。
2. **文档里印出「? 元」**——首版按 `etf_book_capacity_floor_gap.json` 的键名（`best_capacity_5pct_cny`）
   去读，而供给日历那张面用的是 `ceiling_cny`。两个键名并存时只看代码不会报错，是读生成出来的文档时
   看见问号才抓到的。已改为两种拼写都认，并把实值印出来（13,794,151 / 差 6,205,849）。
3. **文档里写死了自检腿数**（r2146 判例：自检计数写死＝自检在撒谎）——已去掉，改由自检自己印。
4. **正文断言与表格打架**——首版正文写「四本各自关着至少两扇门」，改完容量适用性之后
   `all_classes_published` 只剩一扇，正文却还是那句话。已改成从行集里数出来（3/4 本 ≥2 扇，4/4 本第一扇
   都是年限门）。

## 四、未验证（如实）

- 容量数字是**一个书族的单一已定价信封**，不是逐候选定价；本面把这句话印在 `honest[]` 与「限制」节里。
- 风控数字是**一本宽度书、一台引擎、一个 cutoff（2026-12-04）**的；本面只搬运生产者自己声明的字段
  （`width_dd_cost_pp` / `cagr_given_up_pp` / `drawdown_bought_back` / `return_kept`），没有重算，因此
  不能从本面推出「换一本更宽的书回撤会一样」。
- 本面不说年限门的判词对不对（尺子换词的采纳动作归采纳轮，r2550 已把选举尺子的词接进审计），
  也不说 -26.08% 的回撤能不能上线（风控口径属采用决策）。
- 三扇门之外还有别的门（成本 8bp/边、票池幸存者偏差、T+1 执行口径），本面一概没算。
