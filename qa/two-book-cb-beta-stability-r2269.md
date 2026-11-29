# QA 卡 · r2269 · 转债 β 的精度与时间稳定性

**面**：`scripts/two_book_cb_beta_stability.py` → `results/two_book_cb_beta_stability.json`
+ `research/TWO-BOOK-CB-BETA-STABILITY.md`（页面由 `render_md` 渲染，非手抄）
**父面**：`results/two_book_cb_factor_overlap.json`（r2268，β=0.517）

## 本面回答什么

r2268 把钱包转债额度定成 `30% − 0.7 × w_cb_etf × β`，并把「条件 β」留作里程碑。
本面先问更基本的一问：**这个 β 有多准，一个数够不够**——
①抽样精度（解析 / 块自举 / i.i.d. 对照）；②按转债书滞后滚动的波动分档，看状态是否改变 β；
③滚动 β 的摆动里有多少是它**自己的估计噪声**（方差分解）；④把精度与摆动都换算成额度百分点。

## 判词与实测

| | 判词 | 实测 |
|---|---|---|
| 状态 | `THE_STATE_BETAS_CANNOT_BE_TOLD_APART_FROM_ONE_NUMBER` | 低/中/高三档 β=0.511 / 0.537 / 0.485，与**其余日子**比 z=−0.23 / +0.73 / −0.66（均 \|z\<1.96） |
| 时间 | `THE_BETA_REALLY_MOVES_OVER_TIME` | 持有日滚动 β 观测 sd **0.150**，每窗自估标准误均值 0.061 → 噪声只解释 **17.5%** 方差，真实摆动 **0.136** |
| 钱（精度） | `THE_BETA_UNCERTAINTY_IS_WORTH_LESS_THAN_HALF_A_POINT_OF_SLEEVE` | se=0.0221 → 额度 ±0.104pp；95% 区间 [0.473, 0.560] → ±0.203pp |
| 固定值 | `THE_FIXED_NUMBER_MIS_STATES_THE_SLEEVE_BY_MORE_THAN_A_POINT` | 固定 β vs 滚动 β：额度平均差 **2.289pp**、最大 8.046pp、70.3% 持有日超 1pp |
| 今天 | `TODAYS_READING_IS_OUTSIDE_THE_POOLED_INTERVAL` | 最后持有日 2026-07-14 滚动 β 0.650，距全样本 6.01σ |

**结论（可执行）**：常数 β 当「平均该砍多少」是对的（测得准），但**逐日精确拿不到**（真摆动 0.136）。
所以规则继续用常数，但页面/执行单只能写「这段时间平均该砍多少」，不能写成「这一天该砍多少」。

## 复用门（防自己重算一遍）

1. 全样本 β 必须逐位复现父面 **0.516789**（门在 `derive` 里 raise + `--check` 里 rc4）；
2. `rolling_fit` 必须复现父面已发布的滚动分位 0.279 / 0.542 / 0.804（实测最大偏差 4.3e-07）；
3. 分档比较用「档 vs 其余日子」而不是「档 vs 含它自己的全样本」——后者两个估计重叠不独立，z 偏保守。

## 验证

- `--selftest` **23/23 PASS**（含：SE 对撞直接 OLS、常数 β 全 z 在 1.96 内、真实状态依赖 β 被分出 z=+8.58、
  块自举覆盖真值、标签对 t 及以后不可见、平稳波动序列分位均衡、`rolling_fit` 与父面滚动 β 逐位相同、
  纯噪声 β 的噪声份额 ≥0.75、真实斜坡的噪声份额 <0.75、五族判词三态可达、页面契约词）
- `--check` **rc0**（父面摘要 + 窗口对账 + 页面逐字重渲染 + β/SE/区间/分档/n 相加/方差分解/额度恒等式 + 判词重推 + 两道复用门）
- `qa/two_book_cb_beta_stability_negctl.py` **9/9 PASS**（全部在系统临时树，真面零触碰）

## 本轮自捕（都已修）

1. **判据单位错**：阈值按「pp」写却按「比例」比（0.005 vs 0.5）→ 首跑把「±0.20pp」判成「超过半个百分点」。
   JSON 类阈值一律标注单位，判词只读已换算好的 pp 字段。
2. **档位细化判据用错轴**：首版用「桶内天数 <120」判无功效，而高波动桶只有 51 天却 SE 只有 0.053
   （高波动日本身信息更多）——把「天数」换成「SE 与最小天数双门」，并在页面写明各档天数天然不等。
3. **`endswith("POOLED_INTERVAL")` 把 OUTSIDE 也匹配上**，页面把「落在区间外」印成「在」。改为只查 `"OUTSIDE" not in`。
4. `.loc[idx]` 用 bar 索引去取 dropna 后的 pair → KeyError；改 `pair.reindex(idx).dropna()`。
5. `check` 的陈旧门拿「因子窗口末日（2026-07-14）」去比父面「面板末日（2026-11-27）」→ 假 STALE；
   拆成 `window.last`（面板）与 `window.factor_last`（因子重叠窗）。

## 未做／未验证（如实）

- S6 链、全量冒烟、compute_audit、dualrun、attrition、watermark 写面、state 轮号、心跳：全部写共享面，
  本轮 `repo_write_contention` = rc3 CONTENTION（peer pid=52748 存活），按 r1907/r1927 只落**新增文件面**。
- 方差分解假设各窗估计误差独立，相邻 60 日窗高度重叠 → 「真实摆动 0.136」偏乐观（页面已披露）。
- 块长 20 未做敏感性；条件 β 未按篮子波动/市场波动分档；转债 ETF 成分穿透未做。
