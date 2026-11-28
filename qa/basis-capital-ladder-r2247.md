# 验收：基差择时的资本阶梯面（r2247，bm-c）

对象：`scripts/idx_fut_basis_capital_ladder.py` + `results/idx_fut_basis_capital_ladder.json`
+ `research/IDX-FUT-BASIS-CAPITAL-LADDER.md`

起因：同族两个已发布面给同一个「一手」报了两个首档价，且都没说对方假设什么 ——
`idx_fut_carry_open_capital.json` 继承 carry 账本的阶梯印 **1,159,599 元**（IC），
`idx_fut_basis_funding_gap.json` 印本策略自己的净序列（净年化 10.76% / 净波动 3.277%）。
carry 族有 `IDX_FUT_CARRY_CAPITAL_LADDER.md`，basis 族没有阶梯面 —— 这是族内真缺口。

## 一、可运行（实物判据）

| 项 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/idx_fut_basis_capital_ladder.py selftest` | `17/17 PASS`，rc=0 |
| 生成 | `python scripts/idx_fut_basis_capital_ladder.py run` | rc=0，写出 JSON + MD |
| 复算 | `python scripts/idx_fut_basis_capital_ladder.py check` | `{"ok": true, ...}`，rc=0 |

## 二、负控（证明守卫会响，而不是恒绿）

| 负控 | 手法 | 期望 | 实测 |
|---|---|---|---|
| 数字被改 | 手改 `products.IC.per_lot.ann_ret_cny` +1.00 且伪造 `upstream.gap_generated` | rc=4，点名 `IC: per_lot differs` | rc=4 ✅ |
| 上游字节变 | 给 `results/idx_fut_basis_funding_gap.json` 末尾加 1 个空格（语义不变、sha 变） | rc=3，点名 `gap_sha256` 两值 | rc=3 ✅ |
| 还原 | 两个负控各自还原 | rc=0 | rc=0 ✅，且 `git status` 显示上游文件零改动 |

第二枚负控是本轮自捕修出来的：首版用 `gap_generated` 做上游身份，而
`idx_fut_basis_funding_gap.json` **没有 `generated` 字段** → 该键恒 `None == None`，
STALE 腿永不触发（r1311 族：面记的身份必须是盘上真有的东西）。改用三个上游文件的
**字节 sha256（16 位前缀）**，并加一条 selftest 之外的行为验证（上表第二行）。

## 三、数字对账（读者按页面能手算）

页面印的每一列都由两个已发布面的数算出，不重算引擎：

    per_lot.ann_ret_cny = 10.76% × 1,265,040 = 136,118 元
    per_lot.ann_vol_cny = 3.277% × 1,265,040 = 41,455 元
    1 手 @8% 资本       = 41,455 / 0.08   = 518,192 元

| 品种 | 每手名义 | 每手年收益 | 每手年风险 | 自测尺@8% | carry 阶梯 | carry/自测 |
|---|---|---|---|---|---|---|
| IC | 1,265,040 | 136,118 | 41,455 | **518,192** | 1,159,599 | **2.24×** |
| IM | 1,191,800 | 119,061 | 40,545 | **506,813** | 1,169,997 | **2.31×** |

整手与两条约束交叉核对（8% 目标）：

| 资本 | vol 尺手数 | 保证金尺手数 | 实取 | 绑定 |
|---|---|---|---|---|
| 500,000 | 0 | 3 | **0** | vol |
| 1,000,000 | 1 | 6 | **1** | vol |
| 5,000,000 | 9 | 32 | **9** | vol |
| 10,000,000 | 19 | 65 | **19** | vol |

手算核：1,000,000/151,804.8 = 6.59 → 6；80,000/41,455.4 = 1.93 → 1；min=1 ✅
5,000,000：400,000/41,455.4 = 9.65 → 9 ✅

## 四、本轮的产品结论（对 CEO 可读）

**一手不是 116 万，是 51.8 万 —— 条件是按这本策略自己的实测风险、8% 波动目标。**
两个数都对，差在假设：carry 阶梯假设「一手全年都在场」，而基差择时策略平均只有
49.7%（IC）/ 53.0%（IM）的时间在场，空仓时风险真是零，实测 sigma 已经把那段剔掉了。
2.24× 的倍数就是那半天空仓。

配套的表是本面新增的：给定资本 → 整手 → 年收益/年风险/风险占资本/杠杆/保证金占用
（每档 7 行 × 5 个波动目标），以及「同样手数若按 carry 阶梯要多少资本」对照表。

## 五、边界（未做，如实）

- 只读输入，不改 `idx_fut_basis_funding_gap.json` / `idx_fut_carry_open_capital.json` /
  `bench_impact_curve.json` 任一数；本面 --check 会把这三个文件的字节 sha 记进面里。
- 净收益沿用上游 **CAGR（复利）** 口径，与上游面一致；未印算术年化（Σ/年），
  两者差别在 10% 量级收益上 < 0.1pp，但口径不同这件事没有在页面上并列印出（下一轮可补）。
- 杠杆行按「资本只作保证金」算；实际要留追缴缓冲。1σ 日变动未单列一行，
  只给了年化风险（除 √244 可还原），下一轮可把日变动金额直接印出来。
- 整手取整的放大（一手 = 1.265 个策略基座，比策略目标 0.79 手多）已印在
  `per_lot.units_of_book_notional`，但「开 1 手＝比设计规模多 26% 暴露」这句没有成为
  判词，只是表格里的一格。
- 本轮竞争探针 rc=3（peer 交互宿主 pid=52748 存活、3 分钟内写过共享面），
  故未跑 S6 链、未跑 smoke、未改任何共享面、未写心跳与 state 轮号。
