# r2840 · 一张面要能说 STALE，而且说的必须是那个 STALE

本轮在同一族的三个位置上各修了一处，合起来是一条方法：**判陈旧之前先问两件事——它有没有
陈旧这条腿，以及它指的陈旧对象是不是它自己的输入。**

## 一、没有陈旧腿的面，链永远不会付钱（delivery arm）

`results/etf_book_delivery_arm_excess.json` 停在 2026-12-09，而它自己的面板已经到
2026-12-11；`check()` 只重算已发布的算术，从不拿面自己的 cutoff 去比面板的最后一根 bar，
于是它每一轮都读成 `check ok`。链的契约是「只有 check 说 STALE（或面缺失）才跑 refresh」，
所以这张面**两天没动而读数完美**。

读数是被另一个消费者暴露的：`etf_book_preflight` 的 `oldest_faces` 印出
`{'face': 'delivery', 'field': 'evidence_cutoff', 'date': '2026-12-09'}`。
**一个面自己的 check 看不见的滞后，它下游的汇总面能看见**——这是本轮拿到的定位手法。

修法（照 r2762 的范式）：`panel_bar()` 读 `data/daily/sh510300.csv` 最后一行（0.01s，不建面板），
`staleness_note(face_cutoff, panel_cutoff)` 在 check 的最前面判，落后即 `STALE` + rc2。
刷新后读数：cutoff 2026-12-09→2026-12-11，lag1 年化 10.44%→**10.35%**、夏普 1.027→**1.019**、
回撤 -9.86%（不动）、57 窗中位 +8.78pp ≈ **¥1,756,220/年**（20M 档）、判词仍
`DELIVERY_SHAPE_DIFFERS_FROM_WIDTH`。CEO 当日页的口径散布因此从 2 天变 **0 天**（六张带日期的面
全部落在 2026-12-11）。

## 二、探针自己的超时，不是被探对象的判词（深审 8 条「永久红」）

上一轮分离跑的 `scripts/chain_contract_word_audit.py --deep`（pid 8764，1700s）本轮收口：
317 条写手腿 → **298 CURRENT / 11 WORD_APPEARS_AT_RUNTIME / 8 PERMANENT_RED**。
逐条看那 8 条：**7 条是 `rc=124 TIMEOUT after 60s`**——是探针自己的 60 秒上限，不是那些面
说过任何一句红；只有 1 条是面自己的字（`astock_veto_coverage_noise` rc1）。
把「探针跑不完」和「面自己判红」折进同一个词，造出来的正是 r2475 那种**没人治得了的红**。
（修法归下一窗：`PERMANENT_RED` 只留给面自己的词，超时单列 `PROBE_TIMEOUT`。）

## 三、同一个 bar 上的两个计数，先问读数时的覆盖面（veto 覆盖噪声）

`astock_veto_coverage_noise` 判 rc1：「我在 2026-12-11 数到 1030 个合格名，veto 面数到 4996，
同一个 bar 两个数」。真相不是两个定义，而是**我读数时那根 bar 只写好了 20.4%**
（`a_arithmetic.coverage=0.2036`，面自己记着）。补上覆盖腿：覆盖面 <98% = 那根 bar 还在写，
诚实词是 STALE（链会付钱重跑）；≥98% 才是「同一根 bar 的两个计数」。

重跑后（19.2s）面变成：5180/5186 已定价（99.88%）、合格 4997、veto 名单 999、
**drop_share 缺口 16.03pp → 0.74pp**——那个「面板空洞的代价」在写满的 bar 上几乎为零，
这才是这张面要回答的问题。剩下 4997 vs 4996 的 1 名差，按**名单自己的粒度**收口：
veto 名单是池子的 `VETO_SHARE=0.20`，k 名差只移动名单 `0.20k`，所以 k≤4 时移动不足一名
→ 判 `OK` 并把两个数都印出来（`[tail: I score 4997, the veto face 4996 ...]`），
k≥5 仍是 `CHECK FAILED`。容差由这张面自己的算术推出，不是看结果调的。

## 复用的判据

1. 写 check 先问：**这条腿能不能说出 STALE？** 说不出，链就永远不会刷新它（r1850/r2475/r2762）。
2. 说得出之后再问：**它比的是不是它自己的输入时钟？** 比自己的 mtime、比自己算出来的数，
   都会「永远新鲜」。
3. 一个汇总/探针类的面，把「被探对象自己说的话」和「探针没能跑完」分成两个词。
4. 同一个 bar 上两个计数不相等时，先读**读数时的覆盖面**：那是「还在写」与「两个定义」的分界。
5. 残余小差用**被量对象自己的粒度**收口（这里是名单 = 20% × 池），并把两个数印在判词里。

正身：`scripts/etf_book_delivery_arm_excess.py`（selftest 7 组 29 腿）、
`scripts/astock_veto_coverage_noise.py`（selftest 30/30）、
`results/etf_book_delivery_arm_excess.json`、`results/astock_veto_coverage_noise.json`、
`results/chain_contract_word_audit.json`。
