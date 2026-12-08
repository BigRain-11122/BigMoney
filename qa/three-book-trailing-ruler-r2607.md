# QA · three_book_trailing_ruler · round 2607 (bm-c)

- 面：`scripts/three_book_breadth.py`（schema v1→**v2**）→ `results/three_book_breadth.json` + `results/three_book_breadth.md` + `research/THREE-BOOK-BREADTH.md`（自动生成）+ 新研究卡 `research/THREE-BOOK-TRAILING-RULER.md`
- 问题：r2606 的压力日 8% 风险口径用的是**全窗波动**（含未来信息）；换成「t-1 已知波动定仓」这把因果尺后，判词还成不成立？
- 证据截止：2026-12-07（三本书发布序列交集最后一根 bar）· 窗口 1677 bar / 84 月 · 因果尺可用 1617 bar（暖机丢 60）
- 生成时刻：2026-12-08 12:5x

## 1. 运行证据

| 腿 | 结果 |
|---|---|
| `python scripts/three_book_breadth.py selftest` | **21/21 PASS**（v1 的 16 腿 + 新增 5 腿，离线零仓库 IO） |
| `python scripts/three_book_breadth.py run` | rc0，约 60s（含三本书加载器） |
| `python scripts/three_book_breadth.py check` | **CHECK OK: PR 2.976, 1677 bars, cutoff 2026-12-07** |

关键读数（全部来自本次落盘 JSON）：

- 判词：因果尺 `HEDGES_MIXED_IN_STRESS` == 全窗尺 `HEDGES_MIXED_IN_STRESS` → **`SAME_VERDICT_UNDER_BOTH_RULERS`**
- 同日集（77 天）压力日均值：etf **−1.2366%**（全窗同日集 −1.1227，差 **−0.1139 pp**）、cb **−0.0990%**（−0.0756，差 **−0.0234 pp**）、carry **+0.2129%**（+0.2214，差 **−0.0085 pp**）——三条差值**全负**
- 风险差（压力日滚动波动 − 全窗波动）：etf **−0.28 pp**、cb **−1.87 pp**、carry **−4,857 点** → 压力日的滚动波动**低于**全窗平均，因果尺定仓在坏日子更重
- 书间 PR：全窗 2.9755 → 因果 **2.9846**（**+0.0091**）；因果相关矩阵 `etf/cb 0.0715`、`etf/carry −0.0346`、`cb/carry 0.0378`，与全窗同号同量级
- 压力日 84 天中 **7 天**落在 60 bar 暖机期（因果尺无读数），已印 `n_days_dropped_warmup=7`，**不拿 77 天比 84 天**

## 2. 新增自检腿（5 条，逐条可证伪）

| 腿 | 断言 |
|---|---|
| 因果性 | 把最后一根 bar 的收益改成 5.0，**过去所有缩放值逐位不变**（`allclose` 带 `equal_nan`） |
| 暖机 | 缩放后前 **60** 根为 NaN（`win=TRAIL`），不多不少 |
| 尺度 | 静止序列（σ=1.2%/日）缩放后年化波动回到 8% **±2pp** |
| 下限 | 平段序列（0.1%/日）缩放后全部有限且 |值| < 1e3（不出现 1e9 倍杠杆） |
| 判词可重推 | `trailing_8pct.verdict_robust == (trailing verdict == 全窗 verdict)`，且 `by_book` 键集 == ORDER |

## 3. 当轮自捉 3 条（已修）

1. **两把尺子压力日集合不同**（84 vs 77）→ 首版 `ruler_gap_pp = trailing − 全窗(84天)` 把「样本变化」印成「尺子变化」。修法=新增 `full_window_on_same_days_pct`（全窗尺在 77 天同日集上的均值），差值只在同日集上算，并把丢弃天数印进面（r2386 同族：一把尺子，或说明为什么不是）。
2. **carry 的波动被印成 %**：carry 的发布单位是「指数点/手/日」，首版渲染把 `30,652 点` 印成 `30652.07%`，与 r2606 同一类单位谎言。修法=`vol_units` 字段 + 渲染按书分单位（etf/cb 印 %，carry 印点）。
3. **`ruler_gap_pp` 键集只含 cb/carry 而渲染按 ORDER 遍历** → `KeyError: 'etf'`，run 直接崩在渲染步。修法=键集统一 ORDER。

## 4. 同尺与新鲜度（r1934 口径）

- `check` 重载三本书现算相关矩阵与 PR：**同一 cutoff 下数字不等才 CHECK FAILED**；面板前进则先印 `STALE_PANEL` 并 rc0。
- 本轮实跑：同 cutoff（2026-12-07），PR 2.975537 与现算一致 → CHECK OK。
- 父面复用（零重推导）：`three_book_wallet.load_books/align/vol_scale/daily_vol/stats`。
- 新增校验腿：`ruler_gap_pp[k]` 必须等于 `trailing − full_window_on_same_days_pct`（1e-3 内）；`n_days_dropped_warmup` 必须等于 `stress.n_days − trailing.n_days`；`trailing_breadth.delta` 必须等于 `trailing PR − 全窗 PR`；因果相关矩阵须对称、对角线 1、半正定。

## 5. 未验证 / 局限

1. 滚动窗固定 60 bar，未做 60/120/250 窗口敏感性扫描。
2. 因果尺只实时化**风险预算**，未计换手成本、融资利息、波动估计误差 → 仍是研究读数。
3. 压力门仍是全窗 5% 分位（事后口径）。
4. 7 天暖机丢弃未做插补；若这 7 天含全窗最差日之一，同日集比较有选择偏差（已印数）。
5. 「最差日不是最高波动日」是本样本性质，换窗长需重跑。
