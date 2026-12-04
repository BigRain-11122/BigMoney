# QA — 用报价栅格给 top-200 书定成本地板，并把「能做的没边际、有边际的做不起」写成可重算的判词（r2460）

产物：`scripts/etf_top200_tick_floor.py`（run/check/advisory/selftest）·
`results/etf_top200_tick_floor.json` · `research/PREREG-20261204-ETF-TOP200-TICK-FLOOR.md`（先写好再跑，
sha256 落面，含 §8 事后披露）· `research/ETF-TOP200-TICK-FLOOR.md` · `Tools/s6_chain_bmc.py` 一条新腿。

## 要回答的问题

r2459 用**五只宽基**的分钟括号关掉了 top-200 周四夜方向，它自己写着一条未还的债：
那不是这份 200 名的书。本格还债——但不是再找一个估计器，而是用**交易规则**：
ETF 报价 0.001 元一格，一格就是任何价差的物理下界。

## 做了什么

| file | change |
|---|---|
| `research/PREREG-…-TICK-FLOOR.md` | 冻结 α 机制=④ 测量/标定（唯一变化维度=成本下界的定义）；§4 可测性门（≥30 名 / ≥4 桶，每桶 ≥5 名）+ 逐桶经济门 +2.0 pp + 总判三态；§7 五条控制腿（十进制量化/平线退化/非整齐栅格/单位/方向单调）；**§8 事后披露**桶边界非盲 |
| `scripts/etf_top200_tick_floor.py` | `tick_of`（9 位十进制量化）、`tick_bp_of`、`floor_rt_bp`、因果 top-K 逐名入选（与父面同一选择函数）、价格分桶、逐桶 net@1/2/3 档、判词谓词、`check`（漂移分类 STALE vs 真缺陷）、`advisory`（清关桶统计腿，明确不参与判词）、16 腿 selftest |
| `Tools/s6_chain_bmc.py` | `etf_top200_tick_floor`（check/run 对），实测 18.9s |
| `research/ETF-TOP200-TICK-FLOOR.md` | 方法、逐桶表、清关桶统计腿、事后成分、下一条预注册、一般化教训 |

## 判决

`OPEN_IN_BUCKET` —— 但要说清它是什么：

- **与切法无关的结论（可结账）**：全书 221 名、328 个周四，一格宽度均 **8.76 bp**（中位 7.88），
  一档往返地板 **10.76 bp**，而全书 gross 只有 **−7.66 bp** → 净 **−1.61 pp/年**。
  **在最乐观的价差假设下这份书也亏**，这个结论不依赖任何分桶。
- **与切法有关的结论（是假设）**：`[2.0,3.0)` 元带 gross −10.21 bp、一档地板 5.94 bp → 净 **+2.22 pp**，
  刚过 +2.0 门 0.22 pp；**两档掉到 +0.17 pp、三档 −1.87 pp**。
- **该带自己的统计腿（顾问层，不进判词）**：另一种桶定义（逐 session 按当日价格分桶）得
  mean **−11.69 bp**、t **−2.82**、置换 p **0.218**、6/7 年为负——两个定义同号同量级，
  但**都没过父面冻结的统计门**（t ≤ −3.0 / p ≤ 0.01）。

一句话：**能做的名字没有边际，有边际的名字做不起**——便宜的桶（<1.2 元）边际最强（−9~−11 bp）
而一格就 10 bp 以上；贵的桶（≥4 元）一格只剩 1–4 bp 但边际塌到 −2.5 bp，货币基金段甚至翻正（+1.24 bp）。

## 证据

- `selftest` → **16/16 PASS**：十进制栅格 / 平线退化（None）/ 非整齐栅格（最小正差）/ 二进制浮点尘
  （`0.999→1.0` 读回 0.001）/ 单位腿（0.001 @4.138 = 2.42 bp）/ **方向腿**（同一 gross 下价格 0.5→100
  净年化严格单调上升 `[-6.76, -1.56, 1.04, 3.12, 3.588]`）/ 地板算术 / 桶边界与单调 / 判决谓词三向
  （可清关→OPEN、地板吃掉边际→CLOSE、名字不足→INDET）/ **两条驱动真 `check()` 的腿**（原面 rc0、
  改一个字段后 rc3 且说 STALE）。
- `check` 实跑：`CHECK OK: one tick 8.76 bp (median 7.88) floor 10.76 bp vs gross -7.66 bp -> net -1.61 pp
  verdict=OPEN_IN_BUCKET (panel 2026-12-03 == face 2026-12-03)` rc0。
- 链：`--selftest` **19/19 PASS**；`--only=etf_top200_tick_floor --round=2460` → **1/1 rc0**（18.9s）。

## 冒烟红项处置（S1）

轮首 `smoke_reuse_probe` = SMOKE_RUNNING（另一宿主在 695/696 腿）→ 按纪律不另起，转本地新增文件面干活；
收尾复查 = SMOKE_FINISHED **833 腿 / 832 PASS / 1 FAIL**，唯一红 `astock_resid_veto_layer`
（"published cutoff still matches the panel frontier"）。单跑 `check` 复现 rc3
「face recorded 0.619 of names at 2026-12-03, sample now says 0.900」= 同一天内面板继续覆盖（r1861 族），
`run` 重 derive 后 `check` → `OK cutoff 2026-12-03 == panel frontier 2026-12-03, coverage 0.891 vs 0.900` rc0；
三臂读数稳定（B 10.34% / C 9.67% / R 6.95%，B−A +0.2415%/reb t=3.43）。

## 本窗自捕

1. `bucket_of(1e9)` 返回 `None`——最后一个桶写成 `(20.0, 1e9)` 时右端开区间把上界自己排除了；
   改 `float("inf")`，自检留 `bucket(edges)` 腿。
2. 自检合成行缺 `tick` 字段 → `bucket_table` KeyError；同类"合成测试数据与真实行不同构"会在库面静默复发，
   已在 selftest 里补齐并让谓词腿跑真 `bucket_table`。

## 未做（如实）

- 桶边界**不是盲的**（预注册 §8 已披露）：写 §5 前我看过价格分位与逐名 gross/地板表，
  `[2.0,3.0)` 的 +2.22 pp 必须当下一条预注册的假设，不能当已发现的边。
- 冲击成本仍按 1.0 bp/边常数，未按成交额比例；两档/三档已给出但未进判据（判据冻结在一档）。
- 全量 464+1 腿链未跑（本轮只跑新腿 + 单腿）。
- 逐名 tick 只用最近 250 根日线；有除权改价的名字栅格会变大（偏悲观方向，未逐名核查）。
