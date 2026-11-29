# QA 卡 — W1_supply 红块归因对账（bm-c r2300）

对象：`scripts/work_bank_page_audit.py` → `results/work_bank_page_audit.json` + `research/WORK-BANK-PAGE-AUDIT.md`

## 这面回答什么

块看板 W1_supply 说「no open question left」，它的 on_red 说这是「唯一必须人清的缺口」。同一句红可以来自两种病因：
没人写下一题（真断供），还是题写完答完了但银行没翻面（账陈旧）。两者修法相反。本面只读、把 20 条银行行逐条判读。

## 判据（每行一条）

答过 = 研究页存在 ∧ 页里点名本 cell id ∧ 页印出 `cutoff YYYY-MM-DD · **判决词**`。
页在但没有判决词 = 草稿，不计答。`recurring` 行的状态在自己的 results 目录，判 `live`，不许判 `unrun`
（否则下一轮会去重跑一条已在逐日累计的线）。

## 验收

| 项 | 结果 |
|---|---|
| selftest | 7/7 PASS（含两条负控：别家 cell 不算答、草稿不算答） |
| 正式跑 | rc0；bank=20 → answered 17 / blocked 2 / live 1；stale_rows=17 |
| 判词 | `SUPPLY_RED_IS_REAL_BUT_BANK_STALE` |
| 面自证 | 面里明写「翻面不会让红变绿（不产生 open 行）」——防下一轮误把翻面当清红 |
| evidence_cutoff | 2026-11-26（各页自带 cutoff 取最大） |

## 边界（未做的事，如实）

- 未写回银行（CONTENTION 禁共享面写）；翻面动作归 `scripts/work_bank_apply.py --apply`，它自带竞争门。
- 未回答「第 21 张卡是什么值得问」的科学判断——只给出卡候选 `research/WORK-BANK-PROPOSAL-bm-c-r2300.json` 及其依据指针，落库前仍须过功效预检。
- 顺带证伪：r2238 提案卡 `basis_timing_funding_impact` 已被 `results/idx_fut_basis_funding_gap.json` 答掉（该面 `card` 字段逐字指向它），合入=灌已答题。

## 复跑

```
python scripts/work_bank_page_audit.py --selftest
python scripts/work_bank_page_audit.py
```
