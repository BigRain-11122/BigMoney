# QA · 容量过路费面（r2568）

面：`scripts/etf_book_capacity_impact_pricing.py`
结果：`results/etf_book_capacity_impact_pricing.json`
研究卡：`research/ETF_BOOK_CAPACITY_IMPACT_PRICING.md`

## 一、验证（重跑门，不是自述）

| 项 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_capacity_impact_pricing.py --selftest` | **45/45 PASS** |
| 实跑 | `... run` | rc0 · evidence_cutoff=2026-12-04 · names=1545 · N5/N35 各 84 笔调仓 |
| 面校验 | `... run --check` | `{"ok": true, "problems": []}` |
| 负控（空间） | 手改 `net_cagr > flat_cagr` 一格 | check 点名该格（见下） |
| 与 r2567 对齐 | `floor_flat_cagr`（N35, floor=2e8） | **0.0471** == r2567 公布的 4.71%，逐位相同 |

`net_cagr > flat_cagr` 负控：把 N35@8e8 的 `k_1.net_cagr` 抬到 0.20 后 `check` 实跑：

```
{"ok": false, "problems": ["N35 size=800000000.0 k=1 net > flat"]}   rc=1
```
按字节备还原件后再跑：`{"ok": true, "problems": []}` rc=0。

## 二、自捕（都在本轮抓到并已修，记在这里而不是事后抹掉）

1. **尾随性测试把被测那一行也改了**（自检 L4 首版）：`px2.loc[cut:, :] *= 100` 会让 `cut` 行自己的收益炸成 99x，于是「`cut` 行的 σ 不变」这条断言必然失败，看起来像 σ 泄漏了未来。真因是**测试改掉了被测时点的输入**。正法：未来从 `cut` 之后那一行开始改（`px.index[-19:]`），`cut` 及以前的输入一个字节不动，再断言 `cut` 行 σ 恒等。教训：任何「只用过去」的断言，必须保证过去那半段真的没被改。
2. **手算可比式写错了**（自检 L6 首版）：把两条腿都当成参与率 0.01，但 `delta` 是 3:1，a 的参与率其实是 0.03。断言写死 12.5bp，实算 17.99bp，当场失败。正法：断言改成用两条腿各自的参与率写的闭式，不再手抄一个数。
3. **自检数据比书还窄**（L12 首版 KeyError）：`_synth(n_names=6)` 而 `run_face` 要跑 N35——35 个名额、6 个名字，`trades` 恒空，`book_impact` 走空分支缺字段。修的是数据（40 名 / 400 bar），不是放宽断言；同时给空分支补全字段，让「没有交易」也返回同样的键集。
4. **`MIN_HIST=120` 与 200 bar 只差 4 次调仓**：即使不炸，200 bar 下的自检只覆盖 4 次调仓，太薄；一起抬到 400 bar。

## 三、结构披露（不是缺陷，是口径）

- **`k` 未标定**：本机无 1,545 只 ETF 的微观数据；取文献区间 0.3/0.5/1.0，结论要求三档同族，不同族就印 `K_DEPENDENT`。**不得**把某一档读成「真实成本」。
- **等效 per-side 是聚合近似**：逐名冲击按成交额加权折成一个数，再喂单一成本参数；名间差异被抹平（单名最坏 47–84bp 见诊断）。
- **参与率 clamp 25%**：超限不按 sqrt 继续外推，按 clamp 计并**逐笔计数**（N5@2e8 = 404 名次），不悄悄当成能成交。
- **σ=0 兜底**：历史不足 30 obs 的名字 σ 取 0 → 冲击按 0 算（偏乐观）。本面 `unpriced=0`；σ 缺失未单列计数，已记入研究卡「不能读出来的东西」。
- **全部成交假设**：本面不模拟「装不下就不买」（r2567 的 defer 臂），两者未合并定价。
- **`k=0.5` 不是中位数**：三档中间那档，表格逐处标明。

## 四、判词

- 规模面：`K_DEPENDENT`（`per_k = {0.3: IMPACT_COSTS_SIZE_DEPENDENTLY, 0.5: 同名, 1.0: IMPACT_DOMINATES_AT_SIZE}`）
- 地板面：`FLOOR_ALSO_BUYS_CHEAPER_TRADES`（两本书 × 三档 k 共 6 格 `impact_delta_bp` 全部为负，-4.06 ~ -14.41bp）

## 五、未做（如实）

- 本轮**未改共享面**之外的东西以外也**未接** S6 链腿与冒烟腿——但按 r2562 起的竞争窗判语（`PEER_IDLE_ALIVE`），共享面本轮可写，故轮报告/state/心跳照常更新；腿表与冒烟接线留下一轮（一次改动会触发 507+ 腿重付与全量冒烟重跑，本轮时间给了产品）。
