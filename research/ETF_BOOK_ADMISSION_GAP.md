# 四本候选书，离上线差哪一扇门（r2553 bm-c）

**证据 cutoff 2026-12-04 · 选举尺子 `years_for_half` 线 3 · 汇总面，零重新定价**

## 一句话

NONE_PASSES_THE_FIRST_DOOR —— 准入是一条链（年限 → 容量 → 地板上的风控），每本候选的**第一扇关着的门**才是要动的那扇；四本候选的第一扇门都是同一个。

## 逐候选三扇门

| 候选 | 日历判词 | 年限门（years_for_half） | 容量门（已定价信封） | 地板上的风控 | 关着几扇 | 第一扇关的门 |
|---|---|---|---|---|---|---|
| nobond_vt08_adopted | UNADJUDICABLE_PHASE | REFUSE 5/5 相位拒 · 读数 [1, 2]（线 3） | SHUT 69.0% / 地板 20,000,000 | COSTS_RETURN（回撤代价 3.71 pp · 修法 6.99 pp 年化） | 3 | `year_axis` |
| nobond_base | UNADJUDICABLE_PHASE | REFUSE 5/5 相位拒 · 读数 [2, 2]（线 3） | SHUT 69.0% / 地板 20,000,000 | COSTS_RETURN（回撤代价 3.71 pp · 修法 6.99 pp 年化） | 3 | `year_axis` |
| nobond_vt08_floor_050 | UNADJUDICABLE_PHASE | REFUSE 5/5 相位拒 · 读数 [1, 2]（线 3） | SHUT 69.0% / 地板 20,000,000 | COSTS_RETURN（回撤代价 3.71 pp · 修法 6.99 pp 年化） | 3 | `year_axis` |
| all_classes_published | CONDITIONAL | REFUSE 1/1 相位拒 · 读数 [1, 1]（线 3） | UNKNOWN（日历未检查容量 · 不借别人信封） | NOT_REACHED（容量未定价，这一扇没走到） | 1 | `year_axis` |

## 每扇门要动什么（全部抄自已发布回执）

- **nobond_vt08_adopted**（第一扇门 `year_axis`）：the year axis refuses 5/5 phases on years_for_half; the book would have to read >= 3 in that unit, it reads [1, 2]
- **nobond_base**（第一扇门 `year_axis`）：the year axis refuses 5/5 phases on years_for_half; the book would have to read >= 3 in that unit, it reads [2, 2]
- **nobond_vt08_floor_050**（第一扇门 `year_axis`）：the year axis refuses 5/5 phases on years_for_half; the book would have to read >= 3 in that unit, it reads [1, 2]
- **all_classes_published**（第一扇门 `year_axis`）：the year axis refuses 1/1 phases on years_for_half; the book would have to read >= 3 in that unit, it reads [1, 1]

## 三扇门的数字出处

- 容量：已定价信封 13,794,151 元 = 地板的 69.0%（差 6,205,849）；宽度越线 N35_R20 承载 20,808,745 = 地板的 104.0% —— 出处 `results\supply_candidates.json` / `results\etf_capacity_frontier_wide.json`
- 年限：选举尺子与逐相位读数出自 `results\etf_book_admission_ruler_election.json` / `results\etf_book_elected_ruler_phases.json`（本面只搬运，不重读面板）
- 风控：宽度回撤代价与修法代价取自 `results\etf_book_width_vol_tradeoff.json`（生产者自己声明的字段，未在此重算）

## 本面能定什么、不能定什么

- 能定：**3/4 本候选各自关着至少两扇门，4/4 本的第一扇门都是 `year_axis`**；这意味着「再等一阵子」或「换一本更宽的书」都不会单独把它送上线。
- 能定：容量缺口是 620 万级的钱（69.0% → 100%），宽度能补到 104%，但补上之后回撤从 -22.37% 变 -26.08%；把它压回来的包装要付 6.99pp 年化。
- 不能定：本面不说年限门的判词对不对（那是采纳轮的事），也不说 -26% 的回撤能不能上线（那是风控口径的事，属 CEO 保留面口径下的采用决策）。
- 不能定：容量数字来自一本书族的已定价信封，不是逐候选定价；风险数字来自一本宽度书，一台引擎，一个 cutoff。

## 限制（印在面上）

- the capacity numbers are one priced envelope shared by the book family, not a per-candidate price
- the risk numbers are one width book's, on one engine, at one cutoff
- the year-axis state is the calendar's own word; this face does not say the word is right
- no candidate, line, engine, prereg or production file was changed here

## 复跑

```
python scripts/etf_book_admission_gap.py selftest   # 离线自检（腿数由自检自己印）
python scripts/etf_book_admission_gap.py check      # ~0.1s，重derive 比对
python scripts/etf_book_admission_gap.py run
```
