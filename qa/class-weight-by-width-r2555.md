# QA — 宽度分类权重面 r2555 bm-c

面：`scripts/etf_book_class_weight_by_width.py`
→ `results/etf_book_class_weight_by_width.json` + `research/ETF_BOOK_CLASS_WEIGHT_BY_WIDTH.md`

## 一、验证（重跑门，非自述）

| 门 | 结果 |
|---|---|
| `--selftest` | **15/15 PASS** |
| `run` | rc0 · 52s · 5 臂 + 1 引擎恒等对照 |
| `run --check` | **rc0 · ok=true · problems=[]** · verdict 可重推 |
| 引擎恒等 | `W.run_book` 与 `A.run_with_attribution` 在同面板 N20_R20 均 0.1298，差 <1e-9 |

## 二、负控（故意造错，证明门会说话）

| 负控 | 结果 |
|---|---|
| 手改 `verdict` 为 `WIDTH_BUYS_GOLD` | `CHECK FAILED` rc3 · `verdict re-derives to WIDTH_BUYS_EQUITY, published WIDTH_BUYS_GOLD` · 恢复后 rc0 |

## 三、自捕（本窗自己抓到的错，均已修）

1. **控制门选错了对象**：首版用「复现发布于 2026-10-26 的固定数字（15.56%/12.64%）」当门，
   实际面板已从 1,499 只长到 1,545 只，N5 差 0.69pp 直接报 `INPUT_DRIFT`。
   正法＝**引擎恒等**（同面板两引擎对同一格比特一致）+ 把历史数字降为 `published_drift` 披露。
   一张只在数据增长时会变红的门永远关不上（r1934/r1850 同族）。
2. **`check` 的回撤腿方向写反**：首版断言 `min(dds) < dds[0] - 0.02` 就报错，而那一条件
   正是本面的发现（更宽回撤更深），于是绿面被判红。正法＝断言「更宽的臂不得比更窄的臂
   **浅** 2pp 以上」（`b > a + 0.02`），方向与扫描允许的移动一致。
3. **`verdict_for` 空 carried 返回 `None`**：selftest L6c 断言 `[]` 失败。正法＝统一返回列表。
4. **末行打印键名未随重构更新**（`control` → `engine_identity`）：`run` 在面已落盘后崩于
   KeyError。已修，重跑 rc0。

## 四、登记簿与清扫

本面为**新增文件**，无清扫/归档/恢复动作，未过 `treasure_guard`。
`results/etf_book_class_weight_by_width.json` 为新增产物，非登记簿命中件。

## 五、未验证（如实）

- 只扫 R20、8bp、无波动目标、一个 cutoff（2026-12-04）。
- 商品权重＝决策时点持仓权重均值，不是收益归因；毛利 30.1% 出自另一面另一口径。
- 「给商品设权重下限后回撤能否回到 -15% 档」本面**没测**，是下一轮的实测项。
- 未跑全量冒烟（写本卡时另一张分离冒烟仍在跑），故不宣称冒烟全绿。
