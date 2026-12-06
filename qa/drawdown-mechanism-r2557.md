# QA — 回撤机制分解面（r2557 bm-c）

- **产物**：`scripts/etf_book_drawdown_mechanism.py` /
  `results/etf_book_drawdown_mechanism.json` / `research/ETF_BOOK_DRAWDOWN_MECHANISM.md`
- **证据 cutoff**：2026-12-04（面板最后 bar，宇宙 1,545，flips 修复 169）
- **判词**：`THE_RANKING_MADE_IT_WORSE`（beta 腿 -19.41pp / 选择腿 -8.09pp，
  beta 只解释 72% 的跌幅）

## 验收清单

| 项 | 要求 | 实测 | 结论 |
|---|---|---|---|
| 自检 | selftest 全过 | **21/21 PASS** | ✅ |
| 面校验 | `run --check` rc0 | `ok=true, problems=[]` | ✅ |
| 负控① | 篡改 verdict → 必须红 | `CHECK_FAILED verdict re-derives to THE_RANKING_MADE_IT_WORSE` rc1 | ✅ |
| 负控② | 篡改控制 ok → 必须红 | `CHECK_FAILED random-ranking control failed` rc1 | ✅ |
| 负控③ | 恢复后必须绿 | rc0 `{"ok": true, "problems": []}` | ✅ |
| 引擎恒等 | 自建腿链 == `run_book` | 逐点最大偏差 **0.0**（容差 1e-9，不过即拒发 INPUT_DRIFT） | ✅ |
| 两把尺子 | 换算法不换窗口（r2546） | 持仓尺 -8.09pp / 回归尺 -7.70pp，**同判词**（差 0.39pp） | ✅ |
| 随机控制 | 随机书 ≈ 等权池 | 20 抽均值 -26.61% vs 池 -26.56%，差 **-0.05pp**（容差 3.0pp） | ✅ |
| 对数可加 | 选择腿 = 书 − beta 腿 | selftest L3 断言 < 1e-15 | ✅ |
| 顶层 evidence_cutoff | 新批结果必带 | `"evidence_cutoff": "2026-12-04"` | ✅ |
| 链腿 | 接入 S6 并实跑 | `etf_book_drawdown_mechanism` 0.8s rc0（LEGS 500→**501**） | ✅ |
| 链契约 | 加腿同窗付账（r1850） | `chain_contract_word_audit run` → n_legs=501，`check` rc0 `problems=[]` | ✅ |
| 冒烟腿 | 两条腿注册 | `--selftest` + `run --check` | ✅ |

## 本轮修掉的三个实现缺陷（留档）

1. **列重复 → `.at` 返回 Series**：510300 本身就是 equity 类 ETF，`cols + [mkt_col]`
   让 beta 面板出现重复列，`beta.at[d, p]` 返回 Series 而非标量，`np.isfinite()` 直接抛
   `ValueError: The truth value of a Series is ambiguous`。改为 `dict.fromkeys` 去重。
2. **一条随机抽样不是控制，是样本**：控制腿初版只抽一条随机书，落在等权池外
   **3.12pp**（容差 3.0pp）判 FAIL——差的 0.12pp 是抽样噪声。改为 **20 抽均值**并印出
   抽样标准差（2.27pp）与极差。这是本面自己抓自己：一个「必须通过」的控制腿，如果它
   的失败只由抽样噪声决定，那它测的不是代码。
3. **逐调仓快照漏掉 8.0/8.1pp**：类归因初版只在调仓 bar 记快照，而选择腿是**每根 bar**
   挣的，结果只归到 -0.21pp（对数腿 -8.09pp）。改为逐 bar 快照后归到 **-6.78pp**
   （简单收益口径），与对数腿的差是复利交叉项，两面并列印出而非择一。

## 判据可读性（读前冻结，不是事后挑）

`token()` 的判定顺序是承重的：先判「材料」（±5pp），再判「小」（25%）。
若先判 25%，一本 -26% 的书配 -6pp 选择腿（占比 23%）会被叫成「就是市场」，
把发现藏进一个算术巧合里。selftest L8~L11 四条钉死四个分支。

## 与上轮的关系

- r2556 留的两问：①「-23.87% 那本加下限的书与 20.8M 那本各出风控口径」②「找 -25.9%
  回撤的真机制」。本轮做②，且做成了**可加分解**而不是再找一个候选闸。
- 结论与 r2554（规则本的闸碰不到这条回撤）、r2555/r2556（商品是唯一正贡献）**互相印证**：
  8pp 选择腿里 equity 贡献 **-9.08pp**、商品 **+2.03pp**、可转债 +0.27pp。
- 未改任何既有面、未改引擎、未改判线；只新增一件只读扫描面。

## 未验证（如实）

- 一条书、一台引擎、一个 cutoff（2026-12-04）；只扫 N35 / R20 / 8bp，未扫宽度与持有期。
- 回归尺是**窗口内拟合**，是分解不是预测；持仓尺的 beta 覆盖率见回执 `coverage` 字段
  （60 日窗对新生标的会缺，缺的按 0 计并计入覆盖率，未做插补）。
- 「材料门槛 5pp」「小 25%」是读前定的口径，不是统计检验——选择腿 -8.09pp 距门槛
  3.09pp，若口径改成 10pp 判词会翻成 MIXED，这一点写在面里。
- 商品 +2.03pp 与 r2555 的「商品 +0.73%」不是同一把尺子（前者是 w×(r−βr) 的贡献，
  后者是类别持仓收益），不能相减。
- 票池是现存标的（幸存者偏差），与既有各面同族。
