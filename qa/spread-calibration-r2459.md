# QA — 用分钟档把日线价差读数标定到它自己的刻度，并据此关掉 top-200 周四夜方向（r2459）

产物：`scripts/etf_spread_calibration.py`（run/check/selftest）· `results/etf_spread_calibration.json` ·
`research/PREREG-20261204-ETF-SPREAD-CALIBRATION.md`（先写好再跑，sha256 落面）·
`research/ETF-SPREAD-CALIBRATION.md` · `Tools/s6_chain_bmc.py` 一条新腿。

## 要回答的问题

r2458 的通道成本腿只能判 `INDETERMINATE`：CS 在 510300 上读 11.65 bp，而该标的真实价差在一个
0.001 tick 之内（2.42 bp）。母问题没变——**top-200 周四夜 −8.38 bp 这个方向该不该关线**；
缺的是「一个能被这台仪器支撑的成本读数」。

## 做了什么

| file | change |
|---|---|
| `research/PREREG-…-SPREAD-CALIBRATION.md` | 冻结 α 机制=④ 测量/标定；§4 双门（可测性 ≥3 名 / 关线门标定净 <+2.0 pp）+ 统计门沿用父面；§7 零点/正控两腿 |
| `scripts/etf_spread_calibration.py` | 分钟档 tick 检测、1 分钟振幅中位、日线 CS（复用 `_cost.cs_spread`）、`shrink` 标定、父面 tier 重定价、`check`（漂移分类 STALE vs 真缺陷）、14 腿 selftest |
| `Tools/s6_chain_bmc.py` | `etf_spread_calibration`（check/run 对），30.5s 重建 |
| `research/ETF-SPREAD-CALIBRATION.md` | 方法、逐名表、区间读数、逐名下界、自捕、下一个里程碑 |

## 判决

**CLOSE_LINE**：标定后成本 **9.83 bp** 往返 → 净 **−0.75 pp/年**；乐观下界（价差=一个 tick）
**5.86 bp** → 净 **+1.31 pp/年**，仍 < +2.0 pp 门；悲观上界 13.79 bp → −2.82 pp。
标定因子 0.4203（日线读数 = 分针刻度的 **2.38 倍**）。
统计腿未动：`t=−2.682`（门 −3.0）、`p=0.015`（门 0.01）、7/7 年为负、n=328。
**没有在读数之后移动任何阈值。**

## 证据

- `python scripts/etf_spread_calibration.py selftest` → **14/14 PASS**：tick 栅格/不规则/单位三腿；
  2-tick 交替跳动的正控（`med_range/tick`=1.000 落在 [1,3]）；平线零点控制（`zero_range_share=1`、
  `med_range=0`，不被当「便宜」）；`shrink` 算术与退化输入（0/None → None）；判决谓词四向
  （不可测/净不足/统计不过/全过）；货币基金剔除腿；**两条驱动真 `check()` 的腿**（原面 rc0、
  改一个字段后 rc3 且说 STALE）。
- `check` 实跑：`CHECK OK: shrink=0.4203 cost 9.83 bp (floor 5.86 / ceiling 13.79) net -0.75 pp
  verdict=CLOSE_LINE (panel 2026-12-03 == face 2026-12-03)` rc0。
- 链：`--selftest` **19/19 PASS**；`--only=etf_spread_calibration --round=2459` → **1/1 rc0**（30.5s）。
- 链契约词审计面按设计刷新：`run` → n_legs=**464** / n_writer=205 / 0 permanent red；`--check` ok=true。

## 本窗自捕

`tick_of()` 第一版直接相减，`0.001` 读回 `0.001000000000000334` → 自检首腿红。价格栅格步长是
十进制量；改 `round(b−a, 9)`。腿留在 selftest 里防复发。

## 未做（如实）

- 全量 464 腿链未跑（本轮只跑新腿 + 契约审计面）。
- top-200 每名自己的 tick 分布未做——本格最大的外推是「10 只代表 200 只」，已写进下个里程碑；
  预计那条会把读数**推得更差**（低价 ETF 占比高、tick 相对更宽）。
- 冲击成本仍按 1.0 bp/边假设。
- 全量冒烟在飞（detached `results/_smoke_r2460.out.txt`），本轮未等。
