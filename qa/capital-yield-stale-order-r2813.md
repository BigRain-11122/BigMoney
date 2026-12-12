# 资本收益面的红是「比较顺序」造出来的 · r2813 bm-c（2026-12-12 13:4x 窗）

> 正身：`scripts/etf_book_capital_yield.py`（selftest 39/39）+ `scripts/etf_equity_alpha.py`
> + `Tools/s6_chain_bmc.py`（selftest 20/20）+ `smoke_test.py`（新回归腿一条）
> 前因：`qa/smoke-red-r2812-triage.md` 第 8 条（r1934 族第三实弹）

## 一句话

冒烟 8 红里的「资本收益面」不是算术回归，是**这条 check 把自己的输入重建读成了数值漂移**，
于是链的自愈规则（`run_leg` 只认输出里的 `stale` 一词）永远不肯付它自己 0.1s 的重建费，
红就跨轮挂在板上。本轮把它拆成三条可验证的修复并实弹跑绿。

## 修的是什么（三处，按执行顺序）

1. **生产者排在消费者之后（链腿序）**：`etf_equity_alpha`（生产者，~309s）原来在 LEGS 第 3499 行，
   而它的消费者 `etf_book_capital_confirmation`（196）/`etf_book_capital_yield`（205）在 3,300 行之前。
   同一次链跑里，消费者永远判**上一代**股权面 → 每次必漂移。本轮把生产者移到两个消费者之前
   （r2766「读者面必须排在它的生产者之后」同族）。工作量不变，只是位次对了。
2. **check 先比指纹再比数字**：`etf_book_capital_yield.py::check()` 原来先跑 `cross_check()` 的数值漂移，
   最后才扫 `inputs.*.sha16`。于是「另一轮重建了股权面」被印成 `CHECK FAILED: INPUT_DRIFT`
   ——链不会修（不认 FAILED），人也不会修（看着像算术回归）。现在指纹先跑：输入被重建就印
   `CHECK STALE: inputs moved -> ...` rc1，链按既有规则付重建，回来即绿。
3. **cross_check 先判 bar 再判数**：上限切点不同时先回 `CUTOFF_DIFFERS`，而不是等数值先撞 `INPUT_DRIFT`（r1934）。

配套：`etf_equity_alpha.json` 补 `evidence_cutoff`（=面板最后一根 bar，确定性）。**故意不加墙钟
`generated`**：那会让每次重跑都改变 sha16 指纹，把每一个下游面都标成 stale 而实际上没有一根 bar 动。

## 实弹证据

- 修前形态（他宿 10:49 链记录）：`etf_book_capital_yield 0.1s CHECK FAILED: INPUT_DRIFT {"field": "equity_yield", "published": 0.1234, "recomputed": 0.1233}`，同链 3499 行 `etf_equity_alpha 308.8s saved` ——同一跑内先判后建。
- 本窗 `check` → `CHECK STALE: inputs moved -> equity_face,cash_panel` rc1（**说的词对了**）
- `run` → `OK yield ladder written: 10 rungs` rc0
- `check` → `CHECK OK (MATCH) verdict=YIELD_FLAT_TO_CEILING_THEN_DECAYS_TO_CASH rungs=10` rc0
- 链实弹 `python Tools/s6_chain_bmc.py --round 2813 --only=etf_equity_alpha,etf_book_capital_yield`：
  `etf_equity_alpha 225.4s saved` → `etf_book_capital_yield 0.5s CHECK OK (MATCH) ... +refresh(rc=0,0.1s)`
  （生产者先跑 → 消费者说 STALE → 链自动付 0.1s 重建 → 绿；自愈闭环在一次链跑内完成）
- 印章落面：`results/etf_equity_alpha.json` `evidence_cutoff=2026-12-11`；
  探针 `verdict=FACE_IS_STAMPED, drift_lag1_minus_published=0.0`
- 链自检 20/20（571 腿唯一、309 条 check-only 腿都声明了 refresh）
- `etf_equity_alpha` 自检 6/6、`check ok: 4 priced arms 8.53% -> 7.00% (penalty 1.53pp)`

## 自捕一枚

探针改「按判词分支出 why/prescription」时，第一版把 `else` 里的 `word = "FACE_IS_STAMPED"` 丢了
（只留了 why/prescription），`verdict()` 直接 `UnboundLocalError`；自检 3/3 当场抓住并补回。
教训：给分支加字段时，**分支的第一件事（这里的 word）要跟着分支一起搬**。

## 未完成 / 留给下一轮

- 冒烟其余 7 红未动（r2812 卡已逐条定性）：CEO 页三条自盖章、premium 11 腿、链词审计、决策钟 19≠18。
- 新回归腿（`capital yield check calls a moved input stale`）已进 `smoke_test.py`，**尚未在整张冒烟里跑过**——
  下一次全量冒烟是它的首跑，本轮不宣称冒烟转绿。
- r2811 的上限绑定质量面仍未接链腿/冒烟腿。
