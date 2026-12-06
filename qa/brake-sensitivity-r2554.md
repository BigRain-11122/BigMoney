# QA — etf_book_brake_sensitivity (r2554 bm-c)

**判词 `IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT` · 六臂全跑 · 证据 cutoff 2026-12-04**

## 一、本件交付什么

`scripts/etf_book_brake_sensitivity.py` + `results/etf_book_brake_sensitivity.json` + `research/ETF-BOOK-BRAKE-SENSITIVITY.md`。

r2553 把四份回执折成一条链之后留了一个问题：这本书的 **-26.08% 回撤能不能上线**。风控铁律
（`firm/risk/iron_rules.md`）里有三条组合层熔断（单日 -3% 停开仓 / 单周 -5% 降级 / 单月 -8% 停盘），
**没有一条是回撤线**。所以真正的问题不是「-26% 在不在线内」，而是「这几条闸碰不碰得到这条回撤」。

这个问题读曲线答不了：闸会改变闸响之后的持仓。所以本面把闸放进引擎回路里重跑，用
`etf_walkforward_capacity.run_book` 的同一腿链（`run_book_gated`），逐条闸付钱。

## 二、验证（全部在本轮实跑）

| 腿 | 命令 | 结果 |
|---|---|---|
| 离线自检 | `python scripts/etf_book_brake_sensitivity.py --selftest` | **22/22 PASS** |
| 生成 | `...` | rc0，六臂全跑（raw 12.90/0.903/-26.08 与 r2551 发布面**逐位复现，0.0 漂移**） |
| 复检 | `... --check` | **OK verdict=IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT arms=6 iron_fires=0**（86.7s） |
| 抓假（判词被手改） | 把面里 `verdict` 改成 `PATHS_OPEN` 后 `--check` | **CHECK_FAILED: re-derivation differs on verdict**（rc1）→ 恢复后 rc0 |
| 抓旧（输入被换） | 把面里 `inputs.width.sha256` 改成 16 个 0 后 `--check` | **STALE: upstream receipts moved since this face was written (width)**（rc1）→ 恢复后 rc0 |
| 链腿 | `python Tools/s6_chain_bmc.py --round=2554 --only=etf_book_brake_sensitivity` | rc0 86.7s |
| 链合约词审计 | `python scripts/chain_contract_word_audit.py run` / `check` | run rc0 n_legs=499 / check **rc0 n_current=14 problems=[]** |
| 冒烟腿 | 已注册两条 | 分离冒烟 `results/_smoke_r2554.out.txt` 在跑，摘要由下轮 `smoke_reuse_probe` 采信（**本轮不宣称全绿**） |

## 三、读数（本轮结论）

| 臂 | cagr | sharpe | 最大回撤 | 触发 | 空仓日 |
|---|---|---|---|---|---|
| raw | 12.90% | 0.903 | -26.08% | 0 | 0 |
| month_-8（铁律原文） | 12.90% | 0.903 | -26.08% | **0** | 0 |
| month_-7 | 11.93% | 0.847 | -26.08% | 1 | 20 |
| month_-6 | 11.34% | 0.813 | **-28.71%** | 2 | 40 |
| month_-5 | 11.34% | 0.813 | **-28.71%** | 2 | 40 |
| dd_-20_half（规则本里没有的那种闸） | 10.31% | 0.783 | -25.61% | 25 | 0 |

1. **铁律那条闸一次也没响**：83 个月里最差一个月 -7.03%（2020-03），离线 8% 只差 **0.97pp**。
   触发不了的闸不能记功——-26% 不是被熔断放过的，是三条闸本来就不管的那种回撤。
2. **收紧不是更安全，是更深**：-6% 比 -7% 多触发一次，回撤深 **2.63pp**（-26.08% → -28.71%），
   还多付 1.56pp 年化。
3. **回撤形状**：2021-09-14 峰 → 2022-11-01 谷，**413 天 / 14 个月**，单月最差只占整段跌幅 **23%**
   → `SLOW_GRIND`。这类形状下任何单月闸都只能是止血带。
4. **没有一条候选闸把回撤压回窄书 -22.37%**：五条（月闸 -8/-7/-6/-5 与回撤 -20% 减半）里没有一条
   同时做到「回撤 ≤ -22.37%」与「年化不掉 1pp」。

## 四、自捕（本轮自己抓到并修掉）

1. **合成面把闸的符号判反了**——自检首版断言「停盘的臂终值低于不停盘」，在单调下跌的合成面上这是错的：
   停一个月等于躲开一段还在跌的行情，终值应当**更高**。已改为 `halted_arm_ends_above_the_unbraked_arm`
   并在断言旁写明这是该合成面的性质（V 形面才是代价侧，不是这一腿的活）。
2. **`scale=0` 落成 0 权重持仓而不是空仓**——首版 `w = {p: scale/n}`，`scale=0` 得到一组 0 权重，
   `if not held` 永远为假，于是「空仓日」一列恒 0、断言抓不到。已改为 `scale>0` 才建仓，否则 `{}`。
3. **覆盖判定把对照臂也当达标门槛**——首版 `covered = raw["maxdd"] >= 窄书 AND iron["maxdd"] >= 窄书`，
   裸臂当然不达标，于是永远判不了。已改为只看闸那一臂。
4. **判词漏掉了本轮最重要的读数**——首版只有 `IRON_MONTH_BRAKE_NEVER_FIRES`，而真正的发现是
   「收紧闸线会把回撤做深」。已加 `tighter_deepens` 与派生判词，并配 5 条自检腿
   （含「没有更深就留空、不许编造对称性」与「减半仓臂要报出救回多少 pp、代价多少 pp」）。
5. **形态判据用错了尺子**——首版按「单月最差 > -5% 就是慢磨」，把 14 个月的慢磨判成 `SHARP_LEG`。
   已改为「单月最差占整段回撤的比例 ≥ 60% 才算急跌」。
6. **文档里 `%%` 原样输出**——非 `%` 格式化的字符串段里写了 `%%`，生成出来是 `-8%%`。已改。
7. **文档写死「六臂」**——候选闸是五条（raw 不是候选）。已改为按实际候选数写。

## 五、未验证（如实）

- 一条书、一台引擎、一个 cutoff（2026-12-04），闸线只在这本书上读。
- **周闸没有建模**：铁律原文是「降为 TRAINEE」，而 TRAINEE 仍可开仓，规则文本没有可机械映射的仓位限制，
  本面如实留空，不猜。
- 月闸按「月末净值对上一月末」读「当月亏损」（市值口径），不是已实现口径。
- 闸会改变交易时点，所以本面**没有**量过闸后的容量地板（-20% 减半臂也一样）。
- 票池幸存者偏差与前几面同族。
- 任何按敏感线采纳的动作都是准入规则变更（CEO/委员会面），本面只量距离。
