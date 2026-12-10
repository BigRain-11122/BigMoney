# 供给日历面：池子空着，是没题，还是题都过不了自己的日历

判词 **NO_CANDIDATE_PASSES_CALENDAR** —— every candidate the desk has judged was refused by its own calendar: the empty pool is not a missing topic, it is a missing year of evidence

| 候选 | 读数 | 判决 | 未过的检查 | 收据 | 被取代的读数 |
|---|---|---|---|---|---|
| nobond_vt08_adopted | phase | UNADJUDICABLE_PHASE | Y4_top2_share, C1_capacity | results/etf_book_phase_gate.json | CAPACITY_LIMITED via Y4_top2_share, C1_capacity [single_phase · results/etf_book_year_gate/YEAR-GATE.json] |
| nobond_base | phase | UNADJUDICABLE_PHASE | C1_capacity, Y3_worst_year, Y4_top2_share | results/etf_book_phase_gate.json | ADMIT [single_phase · results/etf_book_year_gate/YEAR-GATE.json] |
| nobond_vt08_floor_050 | phase | UNADJUDICABLE_PHASE | C1_capacity, Y4_top2_share | results/etf_book_phase_gate.json | — |
| all_classes_published | single_phase | CONDITIONAL | Y4_top2_share | results/etf_book_year_gate/YEAR-GATE.json | — |

**被弃掉的那份读数里有 ADMIT**：nobond_base 在 single_phase（results/etf_book_year_gate/YEAR-GATE.json）读 ADMIT。同一本书、同一天，两张收据给了不同的话，合并按列序只留第一张（相位）；上面的判词说的是**留下来的那份读数**，不是这本书的全部记录。两份都印出来，读者才知道「池子空」是书的结论还是合并顺序的结论。

## 拒的是书还是尺子（r1426 口径复读）

- 尺子可自判且同样拒：nobond_vt08_adopted, nobond_base, nobond_vt08_floor_050 —— 拒是真的，处置是等证据或重切书
- 无相位集、尺子未复读：all_classes_published

## 拒的理由用的是哪把尺子（r1431 采纳：years_for_half）

- nobond_vt08_adopted refused at years_for_half median 2 vs line 3 (FAIL) -- refused on all 5 phases
- nobond_base refused at years_for_half median 2 vs line 3 (FAIL) -- refused on all 5 phases
- nobond_vt08_floor_050 refused at years_for_half median 2 vs line 3 (FAIL) -- refused on all 5 phases
- all_classes_published has no years_for_half reading on record

选举来自 `scripts/etf_book_admission_ruler_election.py`（fixtures 上选出，不在本书上挑）；每本候选的读数抄自相位闸收据的 caliber 裁定块，本面不重算。判决词不变：换的只是「拒的理由」，不是「拒」本身。

「refused on all N phases」里的 N 与 side 也抄自同一块（闸自己算的），本面只负责印出来（r2549）。它分开的是两件事：每相位同词拒 = 这书的事（换书或重做书）；相位在线两侧 = 这读数还不是证据（r2548：同一批相位下 Y4 在 2 本上侧别混合，选举尺子 5/5 同词）。

## 这个拒法换个大点的窗还在吗（r1433 探针 · 只印不改）

- window: years_for_half median 2/3 vs line 3, 3 fail/2 undecidable/0 pass over 5 starts -> a wider window changes nothing where it can be judged (widest start 2013-01-01 cagr 8.060% maxdd -16.850%; plain arm only, exploratory -- decides nothing)

| 起点 | 尺子中位 | 状态 | 年数 | 年化% | 夏普 | 回撤% |
|---|---|---|---|---|---|---|
| 2013-01-01 | 3 | UNADJUDICABLE_CALIBER | 14 | 8.060 | 0.850 | -16.850 |
| 2015-01-01 | 2 | UNADJUDICABLE_CALIBER | 12 | 8.310 | 0.871 | -16.060 |
| 2017-01-01 | 2 | FAIL | 10 | 8.100 | 0.845 | -15.870 |
| 2019-01-01 | 2 | FAIL | 8 | 9.700 | 1 | -12.560 |
| 2020-01-01 | 2 | FAIL | 7 | 8.530 | 0.886 | -12.990 |

读数抄自 `results/etf_book_window_sensitivity.json`（arm=plain · cutoff 2026-11-06），只重排不重算；这是**探索性**探针：无预注册、无判决、不入账本——它不安检任何人，只是让读者知道「2 年」这个数是不是换个窗就变。

## 这「2 年」是哪两年（r1435 取证 · 只印不改）

- half_year: nobond_vt08_adopted: half of its 7-year net (+82.19pp) is supplied by 2025 +43.06pp, which is the newest FULL year (the last row is a partial year) (dominant year 2025 = +43.06pp = 52.4% of net) -> one year supplies the half [phase set: one_year 2/5 phases] (exploratory -- decides nothing)

| 书 | 方向 | 中位年数 | 主年 |
|---|---|---|---|
| nobond_vt08_adopted | one_year | 2 | 2025 |
| nobond_base | interleaved | 2 | 2020, 2025 |
| nobond_vt08_floor_050 | late | 2 | 2025 |

读数抄自 `results/etf_book_half_year_provenance.json`（cutoff 2026-12-09），只重排不重算。这张表要说的是：尺子把各年净值降序累到一半，它**分不出先后**——所以「前置」是读的人加的词，不是尺子说的。若主年在窗口末尾，那么「钱早就赚完了」这话方向反了：真正要问的是「这一年还能不能复现」。

读法：只有字面 `ADMIT` 算过。CONDITIONAL / REFUSE / UNADJUDICABLE_PHASE 在本面一律是拒——日历闸不肯放行的候选，不能当作「今天就能点火」的供给。「没人写题」要开题，「题都过不了日历」要等证据或重切书，两件事的处置相反，把两种都印成 agenda debt 等于没说。
