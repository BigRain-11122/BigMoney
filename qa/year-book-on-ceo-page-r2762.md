# QA · 2026 年这本书到底跑成什么样（r2762，2026-12-11）

**这一轮交付的是什么**：`results/etf_book_2026_recurrence.json` 早在 2026-12-10 就判出了 `DEFENSE_YEAR_HELD_HALF_UNMOVED`——「2026 是防御年，不是坏年」。但 CEO 每天打开的 `docs/live_usage/LIVE-2026-12-11.md` 一个字没提它：⑥ 里只印这本书的 2026 读数，读者无从知道同一年同池等权跌了 **−11.76%**，也就分不清「书坏了」和「市场跌了」。本轮做四件事：①把面重建到最新 bar（cutoff 2026-12-09 → 2026-12-10）；②在 `scripts/ceo_live_usage.py` 增 `_etf_2026_recurrence_face()`（只读面，不重算），把七年年历 + 2026 拆解 + 两把年表口径印进页面新节 **⑥b**；③修掉这个面「check 永远不喊 STALE」的缺陷并实弹负控；④登记 S6 链腿 + 冒烟腿，让它以后不会再静默陈旧。

## 判据与证据

| 判据 | 证据 | 结果 |
|---|---|---|
| 面重建到最新 bar | `python scripts/etf_book_2026_recurrence.py run` rc0；`evidence_cutoff=2026-12-10`、`generated=2026-12-11 17:05:16`；2026 读数 +1.67%→**+1.46%**、等权 −12.49%→**−11.76%**、超额 +14.16→**+13.22pp**（cutoff 推进的诚实改述） | PASS |
| 面自身算术 | `python scripts/etf_book_2026_recurrence.py check` → `PASS: identity gap 0, every year re-adds, calibers reproduce` rc0 | PASS |
| **STALE 臂实弹负控（r1850）** | 旧 check 只验算术：面冻在 12-09 也永远 PASS，链永远不支付刷新。新增 `panel_bar()`（读 `data/daily/510300.csv` 末行，0.01s）与 STALE 头臂；负控＝把面 `evidence_cutoff` 临时改 2026-12-09 → **`STALE: face cutoff 2026-12-09 behind panel bar 2026-12-10` rc2**；恢复 → rc0 PASS | PASS |
| 只读消费，不重算 | `_etf_2026_recurrence_face()` 只 `_read_json` 一个面；页面无引擎调用 | PASS |
| 自检全绿且新腿真执行 | `python scripts/ceo_live_usage.py --selftest` → **ALL PASS**；r2762 腿 **6/6 实跑 PASS**（2026 答案+基准/防御年命名/等权列刻度/两把年表两侧/仓位系数/缺面拒绝） | PASS |
| 页比所有引述面新 | `python scripts/ceo_live_usage.py check` → `OK — the page is at least as new as all 55 face(s) it quotes` rc0 | PASS |
| 页面日词全部可核 | `python scripts/live_usage_day_words.py check` → `PRINTED_DATES_AGREE`：**184 claims / ok 184 / mismatch 0 / unverified 0 / unmapped 0 / rules 153**；自检 **44/44** | PASS |
| 中文页禁新增英文散文（r1582） | `python scripts/zh_page_prose_census.py` → `hits=6 inherited=6 new=0` rc0 | PASS |
| 缺面不读 0 | 负控腿：`etf_2026` 置 `present=False` → 页面只印「缺面不读 0」，`+1.46%` 不出现 | PASS |
| 链腿真跑 | `python Tools/s6_chain_bmc.py --only etf_book_2026_recurrence` → **0.8s PASS**（check 臂） | PASS |
| 冒烟腿注册 | `smoke_test.py` 新增 `("product: 2026 year book …", "scripts/etf_book_2026_recurrence.py", ["selftest"])`；脚本 selftest **5/5** | PASS |
| 断言作用域（r2082） | 所有页面腿锚在 ⑥b 节（从标题到下一个 `## `），不与页面别处相似数字互相担保 | PASS |

## 页面上印了什么（⑥b 实渲染摘录）

- **一年一句话**：2026 年还没走完（截至 2026-12-10），这本书 **+1.46%**；同一批标的等权拿着是 **−11.76%** → **超额 +13.22pp**。读作「市场跌了，这本书守住正收益」，不是「只赚一点」。
- **不是靠躲**：这一年平均仓位系数 **0.68**，历史（除 2026）中位 **0.722**。
- **钱是哪几笔**：商品 +1.32pp、转债 +0.81pp、权益 +0.80pp（毛计）；最大单个贡献 513500 **+1.52pp**，最大拖累 159519 **−1.28pp**。
- **七年年历**（书净 / 同池等权 / 超额）：2020 +8.16 / +4.50 / +3.65pp｜2021 +8.31 / +1.60 / +6.72pp｜2022 +3.11 / −7.21 / +10.32pp｜2023 +5.88 / −3.60 / +9.48pp｜2024 +15.02 / +8.65 / +6.37pp｜2025 +43.01 / +21.32 / +21.69pp｜2026（部分年）+1.46 / −11.76 / +13.22pp——**七年每一年超额都为正**。
- **年形状**：七年净值合计 84.96%，最好的两年占 **68.30%**（线 70%）→ 「一半净值年数」= 1；同一本书换一把合法年表口径读 **70.81%**（越线）——两个合法口径落在 70% 线两侧，边距小于口径差。
- **诚实边界**：2026 是部分年；这是读数，不是判决——不改年门、不记账、不重跑准入日历。

## 自捕（第一版就是错的）

年历首版把 `ew_years` 直接当百分数打印，页面出现 **+0.05% / +0.02% / −0.07%** 这种数——生产者同一个面里有两把刻度：`years[y].net_pct` 是百分数，`ew_years[y]` 是**小数**（0.045069），而 `y2026.ew_pct` 又是百分数。修法＝在 face 层统一换算（`ew*100`），并加一条腿钉住「每一年的等权列都按百分数刻度打印」，防止下一个人再照抄小数。

## 未做（如实记）

1. 订单票面（`results/etf_book_order/`）与 `research/BEHAVIOR_GUARDRAILS.md` 本轮未改——现有票面已含宽度/容量口径，年历不进票面属设计选择。
2. 全量 S6 链（500+ 腿）本轮未跑，只跑新腿 `--only`；上一轮同样未跑，链面陈旧风险已在轮报告记账。
3. 冒烟全量沿用 06:10:06 的 918/918（r2412），新腿已单跑（脚本 selftest 5/5）。
4. 2026 是部分年，年末收官后本面会自动改述（run 幂等、cutoff 推进）；改述后 ⑥b 随页面重生成自动更新，无需人工改字。
