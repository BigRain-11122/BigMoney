# QA · etf_class_label_audit · r2253（bm-c）

- 产物：`scripts/etf_class_label_audit.py` / `results/etf_class_label_audit.json` / `research/ETF-CLASS-LABEL-AUDIT.md`
- 数据截止：2026-11-27（面板尾 bar）· 面板 1648 名 × 5290 bar · 169 处翻转修复（与属主面同法）
- 本轮形态：`repo_write_contention` rc=3 CONTENTION（同机 peer pid=52748 存活且本轮窗口内仍在写共享面，`results/cpu_fill/STATE.json` 07:07:43）→ 只落新增文件面，不改任何既有脚本/面/链/冒烟腿

## 一、问题（为什么做这一面）

已发布 `results/etf_equity_alpha.json` 印 `gross_share_pct = equity 59.1 / commodity 30.1`，读者据此读成「这本书赚的是权益」。该分桶用名单关键字，商品档词表为
黄金/白银/原油/豆粕/有色/商品/能源化工，而 7 只黄金 ETF 名单写作「金ETF…」「上海金ETF…」→ 一个词都不命中 → 落 equity；波动率兜底只在 <8%/年 时改判，黄金 ~15%/年 不触发。

## 二、做了什么

1. 名单 1648 名逐名过现行规则 → 定位 7 只标签缺陷（代码/名单名/累计毛贡献全列）；
2. 给出两种修法并实测：v1（只加 金ETF/上海金）会多改 1 只——511670「华泰天天金ETF」是货币基金，被推进 commodity；v2（商品档加上两词 **且** 货币档加「天天金」）恰好改 7 只、货币档 59 只不动；
3. 用修好的标签重跑**同一本账**（同面板、同打分，唯一输入差异 `cls`）：归因 59.1/30.1 → **46.4/42.8**；净值曲线逐点最大差 **0.0e+00** → 证明是标签错不是算错；
4. 纯权益袖（真实受影响面）：标的 1496→1489，年化 11.92%→**12.24%**，夏普 0.754→**0.772**，回撤 -27.68%→-27.95%；
5. 对账：本面复现的现行读数与已发布面逐位相符（权益占比 59.1、equity_only cagr 0.1192/sharpe 0.754/maxdd -0.2768/n_cols 1496）。

## 三、验证证据

| 项目 | 结果 |
|---|---|
| `--selftest` | **19/19 PASS**（含 v1 陷阱腿、v2 不误伤腿、超集腿、渲染幂等腿、判词翻转负控腿） |
| `--write` | rc0，写出 JSON + md |
| `--check` | **rc0**（`defects=7 verdict=LABEL_WRONG_MONEY_SAME equity 59.1%->46.4% curve_diff=0.0e+00`） |
| 行为负控 1（页面改一位 46.4→46.5） | **rc3**，点名 `line 31`，还原后 rc0 |
| 行为负控 2（JSON `attribution_delta_pp.equity=-99.0`） | **rc3**，点名同行为 `-99.0pp`，还原后 rc0 |
| 行为负控 3（伪造 `inputs.etf_list_sha16`） | **rc3** `STALE FACE_BEHIND_INPUT`，还原后 rc0 |

## 四、check 覆盖的判据

1. 页面 marker 块逐行 == 由 JSON 重渲染的块；
2. 归因各组占比合计 ≈ 100（0.1pp 舍入容差）；
3. `attribution_delta_pp[k] == fix[k] - now[k]` 逐组；
4. `defect_n == len(defects)`、两个 class_counts 合计 == 面板名数；
5. 缺陷集携带的贡献不为空（否则「7 只」是一句没有重量的话）；
6. inputs 新鲜度（`etf_list.csv` 字节 + `data/daily` 文件集三元组）与 `CLASS_RULES` 现状——两者任一变动即 STALE，不只重算自己（r1935）。

## 五、未做 / 未验证（如实）

- **没有改** `etf_equity_alpha.CLASS_RULES`，**没有**重派生 `etf_equity_alpha` / `etf_nobond_vt`：分类表是共享面，改一次同时移动所有下游读数，属主应「量完再改」；本轮 rc=3 亦禁改共享面。
- 本面未接 `Tools/s6_chain_bmc.py` 链腿、未加 `smoke_test.py` 冒烟腿（二者皆共享面）。
- 未跑 S6 链 / 全量冒烟 / watermark / compute_audit / dualrun / attrition scan（均写共享面）。
- 未写 state 轮号与心跳（peer 持有该两面）。
- 累计毛贡献来自 `results/etf_book_instrument_concentration.json`（无债书口径）；归因与纯权益袖来自全宇宙书口径，两者不同书，页面与 JSON 分别标注、未混用。
- 幸存者偏差：名单是今天在册的 ETF，退市者不可见。
