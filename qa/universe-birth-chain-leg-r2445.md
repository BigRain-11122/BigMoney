# QA — 宇宙出生面 + 链腿（r2445，bm-c）

- 件：`scripts/etf_book_universe_birth.py`（run / check / selftest）、`results/etf_book_universe_birth.json`、`research/ETF-BOOK-UNIVERSE-BIRTH.md`、链腿 `Tools/s6_chain_bmc.py::etf_book_universe_birth`
- 证据目录：`results/_r2445_birth.out.txt`（四臂打印原文）、`results/etf_book_universe_birth.json`

## 过闸记录

| 项 | 结果 | 证据 |
|---|---|---|
| selftest | 9/9 PASS | `python scripts/etf_book_universe_birth.py selftest` |
| check（自面） | CHECK OK arms=4 universe=1542 verdict=NO_NEW_PRODUCT_EFFECT \| SPREAD_ACROSS_NAMES | `... check` rc0 |
| 生产臂自证 | all_vt08 = 11.48% / SR 1.131 / MDD -10.2%，与已发布候选逐位一致 | 四臂打印第 1 行 |
| 切分是分区 | existed 192 + born 1350 = 1542；有效 155 + 698 = 853 = all 的 n_names | JSON + check 断言 |
| 链腿实跑 | `--only=etf_book_universe_birth` rc0，check 1.2s | `results/_s6chain_progress.bm-c.jsonl` 尾行 |
| 漂移语义 | check 会打印 STALE（面板新于面）/ UNMEASURABLE（读不到源，不当新鲜） | 复用 cohort_age 的 24 名探针，selftest 第 9 腿 |

## 结论（读数，不做宣称）

只买 2020 年已在市的基金年化 12.09%（比全池 +0.61pp）；新上市那一半单跑 7.64%/回撤 -17.8%；
禁掉最常被选中的三只只少 0.65pp、它们合计占选票 16.7%。→ 这本 11.5% 不靠新菜单、也不靠少数几只票。

## 明确未覆盖

2020 年在市、后来清盘/合并的基金不在面板里，本面**不能**减掉它们的亏损；这一块如实标为不可测，
不用别的口径冒充已处理。
