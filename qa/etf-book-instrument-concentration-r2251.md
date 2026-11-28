# QA — r2251 ｜ ETF 无债书的钱到底来自哪只票（乐器级归因）

轮：r2251（bm-c ｜ 并发宿主 pid=52748 存活，本轮按 r1907/r1927 只落**新增文件面**，未占 state 轮号、未写心跳）
产出：`scripts/etf_book_instrument_concentration.py` ｜ `results/etf_book_instrument_concentration.json` ｜ `research/ETF-BOOK-INSTRUMENT-CONCENTRATION.md`
日期：2026-11-29 ｜ 数据截止（曲线末端）：2026-11-27

## 本轮回答的问题

已发布的无债 ETF 书（`results/etf_nobond_vt.json` 的 `nobond_base`，n5/r20/10bp）年化 ~15%。
它是一个可复用的规则，还是三四只票的运气？此前没人量过。

## 方法（为什么不是「粗略归因」）

引擎逐 bar 做 `equity *= (1 + Σ_p w_p·r_p)`、逐调仓做 `equity *= (1 − cost·turn)`，
因此：每 bar 的对数收益按 `r_p / r_tot` 拆、每次调仓的成本对数按 `turn_p / turn` 拆。
两种拆分都是**可加的**，所以

    Σ_sym gross_log + Σ_sym cost_log == log(final_equity)

是恒等式而不是近似。脚本同时重放引擎（同参数、无 overlay），把重放曲线与
`etf_robust_pf.open_to_open_equity` 的曲线逐点对撞，**不平就不许发布**。

## 通过的门

| 门 | 结果 | 证据 |
|---|---|---|
| 复刻曲线 == 引擎曲线 | **drift = 0.0e+00**（1672 bar，逐点最大绝对差） | derive stdout 第 2 行 |
| 归因恒等式 | **residual = 4.4e-11** | derive stdout 第 3 行 |
| selftest | **8/8 PASS** | `python scripts/etf_book_instrument_concentration.py selftest` |
| derive | rc 0 | 面 + 页同时写盘 |
| `check` | **rc 0** | 五项数值重算 + 上游新鲜度 + 页面逐行比对 |
| 上游同书同截止日 | 本面 14.9036% vs 发布 14.9000% → **差 0.0036pp**（发布面 cagr 存 4 位小数） | `linkage.diff_pp_at_upstream_cutoff` |

## 三条行为负控（全部实跑，跑完各自还原）

| 负控 | 期望 | 实测 |
|---|---|---|
| 页面上把 `15.08%` 改成 `15.09%` | rc≠0 且点名行号 | **rc=1**，`STALE DOC_DRIFT ... line 3: page='\| book (all bars) \| CAGR **15.09%**...'` |
| JSON 里把 `concentration.cagr_pct` +10 | rc≠0 且点名字段 | **rc=1**，`cagr 25.0764 != recomputed 15.0764` |
| 伪造 `linkage.upstream_bytes_sha16` | rc≠0 且说 STALE | **rc=1**，`STALE upstream etf_nobond_vt.json bytes moved (deadbeef... -> e719648703faf1b0)` |
| 三控还原后 | rc=0 | **rc=0** |

## 读数（全部由面渲染，页面无手抄数字）

- 6.9 年持有过 **122 只** ETF（无债宇宙 1539 只），其中 72 只赚钱。
- 最大单只占总 |贡献| 的 **6.97%**，前 3/前 5 只占 15.49% / 22.07%；
  HHI **0.0208** ⇒ 有效独立注数 **≈48**；拿到 80% 毛利需要 **30 只**。
- 反事实（同日期同权重，该名字的仓位改成现金、不许换第 6 名）：
  去掉第 1 名 → 年化 12.90%；去掉前 3 → 10.38%；去掉前 5 → **8.46%**。
  即把最赚钱的 5 只全部删掉、而且不给替代，这本书仍然有 8.46%（同期 510300 ≈ 0.1%）。
- 钱的结构：黄金族 5 只占了前 5 名里的 4 个（518800/518880/159937/159934），
  另一支主力是纳指 QDII（513300/513100）。也就是说这本书赚的是「黄金 + 美股科技」两段趋势，
  但趋势是按规则轮上去的，不是押注。

## 本轮发现的缺陷（未修，交给分类器属主）

`etf_equity_alpha.classify()` 用名称关键词 + 波动率兜底分档，**漏了「金ETF」这一写法**：
518600 金ETF广发、518680 金ETF富国、159830、159831、518860、518890、159834 共 **7 只黄金 ETF
被标成 equity**（占 |贡献| 8.45%，其中 518600/518680 还在前 8 名）。
黄金低波，所以波动率兜底与错误同向、不会自纠。
对本书收益**零影响**（equity 与 commodity 都在无债宇宙内），但会让已发布面的
「equity 51.5% / commodity 46.5%」这一行失真。
修法（一行）：在 `CLASS_RULES` 的 commodity 关键字里补 `金ETF`/`金基金`，再重派生
`etf_equity_alpha` 与 `etf_nobond_vt`。本轮不改共享面（rc=3）。

## 未做 / 未验证（如实）

1. **未接 S6 链、未加冒烟腿**：`Tools/s6_chain_bmc.py` 与 `smoke_test.py` 都是共享面，rc=3 下禁改。
   下个非竞争轮补（与 r2250 的待办同一条路）。
2. **未写心跳 / 未占 state 轮号**：`fleet/machines/bm-c.json` 与 `state-bm-c.json` 由并发宿主持有。
3. 幸存者偏差：宇宙是今天在册的 ETF，退市者不可见 —— 这会让「持有过 122 只」偏多不偏少。
4. 反事实禁止替代（第 6 名不顶上），因此是**下界**：真实失去这 5 只的代价更小。
5. 口径 = `entry_lag=0`（与所有已发布数字同口径）。`entry_lag=1` 的代价已由
   `results/etf_nobond_vt.json` 的 caliber 块单独发布，本面不重复计。
