# QA · 定投的两句话接进 CEO 一页纸（r2759，2026-12-11）

**这一轮交付的是什么**：前两轮把「照护栏一月频注资这本书会怎样」量了出来（r2757：58 个起投月 × 三臂 IRR，定投书 +15.22% vs 定投 510300 −0.11%），又把它最脆的一环钉死（r2758：月内第 1/5/10/15/20 个交易日，中位跨度 0.057pp）。但这两句话只活在 `results/` 与 `research/` 里——CEO 每天打开的那一页一个字没提（r1782 形状：不在读者页面上的读数不是产品）。本轮在 `scripts/ceo_live_usage.py` 增 `_etf_dca_face()`（只读两个已发布面，不重算、不重实现），把**钱加权答案 + 注资日无关性 + 现金腿**印进页面新节 **⑩e**。

**为什么是 ⑩e 而不是塞进 ⑥**：⑥ 的账本是 **12 名** vol_target 8% 书（`book_identity.ledger.n_hold=12`）；定投面量的是 **bond-free·5 名·8% 波动目标** 书——与 ⑩c/⑩d 同一条路径。两本书的数不可横比，所以页面写死「**不是 ⑥ 那本 12 名账本**」，并由腿钉住这句字面。

## 判据与证据

| 判据 | 证据 | 结果 |
|---|---|---|
| 只读消费，不重算 | `_etf_dca_face()` 只 `_read_json` 两个面（`results/etf_book_dca_money_weighted.json` / `results/etf_book_dca_day_offset.json`），无引擎调用 | PASS |
| 自检全绿且新腿真执行 | `python scripts/ceo_live_usage.py --selftest` → **ALL PASS**；r2759 腿 **9/9 实跑 PASS**（三臂数字/赢面分母/护栏句/书身份/注资日两腿/现金腿/缺面拒绝/异日拒绝） | PASS |
| 页比所有引述面新 | `python scripts/ceo_live_usage.py check` → **OK — the page is at least as new as all 52 face(s) it quotes** | PASS |
| 页面重生成 | `run` rc0 → `docs/live_usage/LIVE-2026-12-11.md` + `.json` 孪生 + `LIVE-latest` 指针；⑩e 节渲染 7 行（见正文锚） | PASS |
| 中文页禁新增英文散文（r1582） | `scripts/zh_page_prose_census.py` → `hits=6 inherited=6 new=0` rc0 | PASS |
| 缺面不读 0 | 负控腿：把 `etf_dca` 置 `present=False` → 页面只印「缺面不读 0」，`+15.22%` 不出现 | PASS |
| 两句话不跨日并排（r1830） | 负控腿：把注资日面换成异日 → 页面印「不是同一天」且「哪一天注资都行」不出现 | PASS |
| 断言作用域（r2082） | 所有腿锚在 ⑩e 节文本（从标题到下一个 `## `），不与页面别处的相似数字互相担保 | PASS |
| 数字全部来自面 | 页面逐项对应面字段：`median_book_irr_pct` / `median_index_irr_pct` / `median_lump_irr_pct` / `median_irr_edge_pp` / `share_starts_book_wins` / `median_dca_vs_lump_ratio` / `share_starts_dca_drag_gt_5pct` / `median_irr_spread_pp` / `share_starts_gap_gt_2pp` / `median_gap_pp` / `max_gap_pp` / `cash_path.*` | PASS |

## 页面上印了什么（⑩e 实渲染摘录）

- 一句话：58 个月 × 5 万（合计 1,200,000 元）→ 书 中位 IRR **+15.22%**（终端约 2,003,656 元）；同一日历投 510300 **−0.11%**（1,195,732 元）；中位边际 **+14.58pp**、赢面 **58/58**
- 护栏句：一次性投这本书中位 **+13.91%**；定投终端只有一次性的 **93.2%**、**63.8%** 的起点落进「不到 95%」
- 注资日：五档跨度 **0.057pp**（线 1.0pp）、**0/57** 出现 >2pp、逐起点中位差 0.18pp / 最大 0.74pp、偏移 1 逐位复现（0.00pp）
- 现金腿：注资当天只有 **73.3%** 投进书里（现金权重 26.7%）、**78.3%** 落在降杠杆的书里（6,840 个注资日）
- 出处：两面各自 `generated` / `cutoff` / 判词

## 未做（如实记）

1. 读者面只接了 CEO 一页纸；订单票面与 `research/BEHAVIOR_GUARDRAILS.md` 护栏原文**本轮未改**（护栏条文要不要写「哪一天都行（≤0.8pp）」留作下一刀）。
2. 对照臂只有 510300；同池等权 / 12 名交付卡的定投面仍未量（银行已记，非漏项）。
3. 链腿/冒烟腿**未新增**：`ceo_live_usage` 已有 run+check 链腿与 selftest 冒烟腿，本轮只增强它们的断言面（9 条新腿由同一入口执行）。
4. 全链未重驱；冒烟全量沿用 06:10:06 的 918/918（r2412），新腿已单跑。

## 一句话

「每月投钱进来会怎样」以前是一句没人算过的护栏，现在这一页把它连同它的价格（比一次性少 6.8%）、它最脆的一环（哪一天都行，≤0.74pp）和它的现金腿（26.7%）一起印出来了——读者可以照着这句话行动，也可以照着这句话反驳。
