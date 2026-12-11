# QA — 12 名卡在 2,000 万地板上的容量与冲击费（r2747）

**面**：`scripts/etf_book_card12_capacity_toll.py`
**产物**：`results/etf_book_card12_capacity_toll.json`（cutoff 2026-12-10）· `research/ETF_BOOK_CARD12_CAPACITY_TOLL.md`
**回答的卡**：`research/WORK-BANK.json::card12_capacity_toll_at_floor`（r2746 入册，status=queued）

## 完成判据（本司清单）

| # | 判据 | 证据 | 状态 |
|---|---|---|---|
| 1 | 脚本可跑、可自检、可判过期 | `--selftest` **25/25 PASS**；`run` rc0；`check` rc0 `CHECK OK` | PASS |
| 2 | 判据先写后看数（预注册） | 阈值全部从卡里读（H1 9,123,940 / H2 1.5pp / H3 5% / H4 0.05pp），脚本 `card_spec()` 零硬编码 | PASS |
| 3 | 引擎/尺子不重实现 | import `R.open_to_open_equity` / `T.cost_fn_for` / `C.ImpactCost` / `P.prep_panel`；容量口径逐字沿用 `etf_capacity_frontier.py` 的 `|Δw|/ADV20` | PASS |
| 4 | 复现门（对父面） | 12 名卡 vs `etf_book_production/latest.json`：cagr 0.0957 / 夏普 0.987 / 换手 0.932，**漂移 0.0**（按发布精度比） | PASS |
| 5 | 尺子门（对前沿） | 同尺在无波动目标 12 名书重推 p90 = **9,157,509** vs 发布 **9,123,940**，相对差 **0.37%**（容差 5%，该面无 cutoff） | PASS |
| 6 | 交易量恒等式 | 由 diag 重算的换手均值 **0.932** == 引擎自报 **0.932**（85 个决策日） | PASS |
| 7 | 读数不跨书混算 | 卡的（8% 波动目标）书与前沿的（无波动目标）书**分块**发布；两本书的容量从不相加/平均 | PASS |
| 8 | 诚实披露口径差 | 冲击臂 entry_lag=0（引擎拒绝 cost_fn + 移动成交 bar），卡声明 entry_lag=1 → 写进 `config.entry_lag_note` 与卡片「口径披露」节 | PASS |
| 9 | 系数不冒充标定 | k=5/10/20 三档全印；k=10 已越 1.5pp 线 → `toll.line_straddled_by_k=true`，卡片写明「卡闸在系数上不稳健」 | PASS |
| 10 | 缺 ADV 不静默 | 缺腿计数 `missing_adv_legs`，>0 时判词退到 `CARD_CAPACITY_NOT_MEASURED`（本批 0） | PASS |
| 11 | 接线（链/冒烟） | `Tools/s6_chain_bmc.py` 新增 `card12_capacity_toll` 腿（check/run 双动作）；`smoke_test.py` 新增冒烟腿跑 selftest；两文件 `py_compile` 绿、链 `--selftest` 20/20 | PASS |
| 12 | 入册回写 | 卡 status → answered，带 verdict / 三条读数 / 证据指针 | 见交接 |

## 读数（发布值）

* 卡自己的书（12 名·R20·8% 波动目标）重放 **85** 个决策日：
  * 5% 参与率闸：**全决策日最低容量 6,944,444 元**（p90 口径 12,019,231 元）
  * 1% 参与率闸：全决策日最低 1,388,889 元（p90 2,403,846 元）
  * 最紧决策日 **2024-05-22**（159831）
* 已发布 9,123,940 是在**无波动目标**书上的 **p90** 读数：同书改成全决策日最低 = **6,024,096 元（-34.0%）** → `PUBLISHED_CEILING_IS_A_P90_READING`
* 2,000 万上：最紧单名参与率 **14.40%**（闸 5%）→ 越线；已发布 9.12M 上也是 **6.57%** → 同样越线（说明 9.12M 从来不是「每天都能买到」的数）
* 年度冲击费（k=5，20M）：**-0.77pp/年（-154,000 元）**，卡闸 1.5pp → 过线；k=10 **-1.53pp**、k=20 **-3.04pp**
* 判词：`FLOOR_BEYOND_THE_CARDS_OWN_RULER`；卡判据 H1 FAIL / H2 PASS / H3 FAIL / H4 PASS

## 结论（回答卡的两个 decides）

(a) LIVE 页与交付卡**不应**继续按 2,000 万地板报价；按全决策日最低容量报价 = **6,944,444 元**（保守档），或按 p90 报 12,019,231 元并标注「典型日」。
(b) 2,000 万地板在这本书上不成立 → 只能由宽度路线（N35@20.8M，r2704/r2708 已定价）承担；卡自己的口径下不记这笔钱。

## 未做（如实记）

* 本面**未**改 `candidate_year_gate.py::CAPACITY_FLOOR_CNY`（判据常量属预注册线，非本面可动）；
* `etf_book_publish_decision.json` 里「at 5% about 9.12M CNY」一句仍是 p90 口径的陈述，本面把它的口径写清楚了，但**未**回改那张已发布面的措辞（留待其自带重推周期）；
* 链腿与本冒烟腿的**首次全量**执行要等下一张整链/整冒烟。
