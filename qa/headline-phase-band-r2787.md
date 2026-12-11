# QA — 发布 headline 是「一个网格的一次抽样」；回撤那格是好运（r2787）

- 轮次：r2787（bm-c）
- 产品面：`results/etf_book_headline_phase_band.json`
- 生成器：`scripts/etf_book_headline_phase_band.py`（自检 19/19·CMDS 白名单 run/check/selftest·未知词 rc2 先于写盘）
- 研究卡：`research/ETF_BOOK_HEADLINE_PHASE_BAND.md`
- 证据截止：2026-12-11（面板 5300×1550，flips 169；起点 = 2020-01-02 起 20 个交易日，覆盖一个完整 20 日调仓周期）

## 问题（跑之前写死）

在册去债书的发布数（`results/etf_nobond_vt.json`：CAGR 11.42% / Sharpe 1.125 / MDD -10.21% / 最差年 +0.97% / 0 负年）
是一张决策网格的一次抽样——每 20 个交易日调仓、从 2020-01-02 起算。把同一本书的起点向后挪
0..19 个交易日（同一段历史，不换算法、不换参数），读者会印出什么？发布点落在分布的哪个位置？

这是 r2786「配对差 20 起点」的另一半：r2786 量候选 vs 在册的差；本面量**在册自己**的 headline。

## 判据（跑之前写死）

| 判据 | 线 |
|---|---|
| R0 复现门 | offset 0 重跑必须等于 `etf_nobond_vt.json`（cagr/sharpe/maxdd，abs 5e-4）；不等=拒绝发布判词（rc3） |
| R1 逐起点行 | cagr / sharpe / maxdd / vol / worst_year / neg_years / years / n_bars / turnover |
| R2 分布 | 每列 min/p25/median/p75/max/spread + 发布点 rank（严格低于发布读数的起点占比） |
| R3 相位价 | spread_pp × 发布容量（YEAR-GATE nobond_vt08_adopted 的 1 天 5% ADV 容量，读面不手抄） |
| 判词 | `HEADLINE_IS_A_LUCKY_DRAW`（rank>0.75）/ `HEADLINE_IS_AN_UNLUCKY_DRAW`（rank<0.25）/ `HEADLINE_IS_MID_BAND`（[0.25,0.75]） |

独立标记：`BAND_WIDER_THAN_ONE_PP` / `SIGN_STABLE_EVERYWHERE` / `A_NEGATIVE_YEAR_APPEARS` / `SHARPE_SPREAD_OVER_0_20`。
判词只取在册臂（nobond_vt08）的 CAGR rank；nobond_base（无波动目标）同网格同列为对照。

## 读数

复现门：offset 0 对发布面三列差 **0.00000000**（cagr 0.1142 / sharpe 1.125 / maxdd -0.1021 全等）。

**在册臂 nobond_vt08，20 起点：**

| 读数 | 发布点 | 中位起点 | min | max | spread | 发布点 rank |
|---|---|---|---|---|---|---|
| CAGR | 11.42% | **9.14%** | 4.12% | 12.68% | **8.56pp** | 0.65（中带） |
| Sharpe | 1.125 | **0.897** | 0.443 | 1.217 | 0.774 | 0.65 |
| MDD | **-10.21%** | -13.13% | -21.63% | -8.60% | 13.03pp | **0.85** |
| 最差年 | **+0.97%** | **-5.23%** | -13.25% | +3.97% | 17.22pp | — |
| 负年数 | 0 | 2 | 0 | 3 | — | — |
| vol | 10.48% | 10.62% | 10.16% | 11.60% | 1.44pp | — |

**对照臂 nobond_base（无 8% 波动目标）：** CAGR 6.55%~20.31%（spread **13.76pp**）、MDD -13.46%~-37.86%（spread **24.40pp**）、
负年 0~3。带比在册臂更宽——波动目标压缩了相位带宽（这正是它存在的价值），但没有消除它。

判词：**HEADLINE_IS_MID_BAND**（在册 CAGR rank 0.65）；标记 `BAND_WIDER_THAN_ONE_PP=True`、
`SIGN_STABLE_EVERYWHERE=True`（20/20 起点 CAGR>0——方向稳健）、`A_NEGATIVE_YEAR_APPEARS=True`（16/20 起点印出负年，
发布点是 4 个「0 负年」起点之一）、`SHARPE_SPREAD_OVER_0_20=True`。

相位价：CAGR spread 8.56pp × 容量 5,704,149 CNY ≈ **48.8 万元/年**（印出来，不判定）。

## 怎么读这条带（读者面）

1. **方向是稳健的，幅度不是。** 20/20 起点 CAGR>0，但读者看到的 11.42% 是 65 分位——典型起点只有 9.14%，
   最差 4.12%。单点不能当承诺；读者要预期的是「4%~13% 区间里属于中上位置的一次抽样」。
2. **回撤那格是好运。** 发布点 -10.21% 在 20 个起点里第 3 浅（rank 0.85：17/20 个起点的回撤比它更深）。
   同样这本书从 2020-01-17 起，最大回撤 -21.63%，是发布点的两倍。**读者拿 -10% 当仓位预算，会在
   绝大多数起点上低估风险。**
3. **最差年 +0.97% 同样是好运。** 中位起点的最差年是 -5.23%，16/20 起点印出负年（最多 3 个）。
   「0 负年」是 4 个起点才有的性质。
4. **波动目标做对了它承诺的事，但只做对了那件事。** vol 带只有 1.44pp（10.16%~11.60%），波动目标确实
   贴着 8% 目标区；但它压不住 CAGR/MDD 的相位差（那是持仓路径差，不是波动差）。

## 自捕

1. **臂名踩了源面标签坑（r2767 家族）**：首跑用 phase 面的标签 `nobond_vt08_adopted` 去查 `etf_nobond_vt.json`，
   源面里叫 `nobond_vt08`——`FATAL missing arm` rc3 当场拒绝发布、零面污染。修的是标签，不是判据。
2. **首版自检里写过一条恒真腿**（L13 `not exists or True`），临写卡前自己抓出，改成真腿：调用纯函数前后
   对 OUT_JSON 的 mtime 做恒等断言（r2785 自捕同族「恒真腿」）。
3. **`--selftest` 首版会被 CMDS 白名单拒**（r2786 自捕④同族）：dispatcher 先归一化 `--selftest`→`selftest`，
   未知词仍 rc2 先于写盘。
4. **判词只看 CAGR rank，不看 MDD rank**——MDD rank 0.85 是写进读数、写进「怎么读」的事实，但没有让它
   改判词；判词规则是跑之前冻结的，看到数据后改判据属犯规（r2786 自捕①的教训），这里只在规则允许的
   读者节里把两列并排说出来。

## 诚实边界

- 本面测的是**起点偏移**这一维；它不测 20 日调仓步长的其他取值（10/40 日已在 `etf_robust_pf` 网格里），
  也不测票池构成变化（幸存者偏差仍按既有披露）。
- 20 个起点共享同一段历史（2020-2026），不是 20 条独立样本；spread 是「这段历史里网格位置的影响」，
  不是「未来任意起点的保证」。
- 相位价 48.8 万元/年用的是 ygate 的 1 天 5% ADV 容量口径（5.70M）；容量面若更新，这个数随容量线性变，
  脚本每次 run 从面上重读，不手抄。
- 本面未接 S6 链腿、未登记冒烟腿（本轮 CONTENTION，add-only；三项共享面动作留首个 rc0 轮）。
