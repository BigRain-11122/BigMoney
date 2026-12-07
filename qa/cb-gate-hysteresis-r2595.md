# QA — cb_gate_hysteresis (r2595 bm-c)

**判词 `HYSTERESIS_CUTS_BOTH_WAYS`（2/7）· 切换 `FLIPS_FALL_MONOTONE_AS_BAND_WIDENS` · 证据 cutoff 2026-12-07 · 8 条带（0.80→0.45）**

## 一、本件交付什么

`scripts/cb_gate_hysteresis.py` + `results/cb_gate_hysteresis.json` + `research/CB-GATE-HYSTERESIS.md`。

父面 `cb_gate_dial` 用**同一条线**做两件事：溢价百分位进前 20%（pct ≥ 0.80）就减到 keep，掉回同一条线以下就恢复满仓。
这是没有死区的比较器。r2593 已经证明「闸挣的钱全在回来那一段、快回补赢慢回补」，但没有问过
**切你出去的那条线该不该和放你回来的那条线是同一条**。本面给它加一条死区（Schmitt 触发器）：

```
pct >= 0.80            -> THROTTLED（减到 keep=0.25）
pct <  refill_q        -> FULL（回满 100%）
refill_q <= pct < 0.80 -> 保持原状态（不动，不产生交易）
```

`refill_q = 0.80` 是空死区 = 父面；0.75→0.45 共七条窄到宽的带子全部照印，**不选点、不进试验台账、不写 SEED**。

**钱的三行**：

- 年化 **从来没有赢过**：七条窄带的年化差全为负，最好的一条 −0.53pp。
- 回撤 **在每一条窄带上都更浅**：空死区 −22.32%，所有窄带 −20.99%；夏普升高的来源在这里（分子没涨，分母变小）。
  最甜的两格 0.70（+0.0205 夏普）/ 0.65（+0.0114），但按 r2289 单格最优不能变成规则。
- 成本 **真的省下来了**：空死区累计付 0.26520，最省的一条 0.18616，省 0.07904（约 30%）——死区内不动的地方不产生交易。
- 死区太宽会崩：25pp 以上三条夏普落到 0.8195–0.8339、年化掉 2.10pp 以上（等便宜得太多才回补 = 在最便宜那段仍然空仓）。

## 二、验证（全部在本轮实跑）

| 腿 | 命令 | 结果 |
|---|---|---|
| 离线自检 | `python scripts/cb_gate_hysteresis.py selftest` | **9/9 PASS** |
| 生成 | `... run` | rc0，写 `results/cb_gate_hysteresis.json` + `research/CB-GATE-HYSTERESIS.md` |
| 硬腿（空死区=父面） | 自检 L6 + `check` | 与 `cb_gate_dial.replay_dial(keep=0.25)` **max dev 0.000e+00**（tol 1e-12） |
| 复检 | `... check` | **CHECK_OK**：8 格逐位重推 + flips 重推 + 判词/band 判词重推 + 面板尾 2026-12-07 |
| 抓假（判词被手改） | 副本改 `verdict=HYSTERESIS_HELPS_IN_MOST_BANDS` 后 `check <副本>` | **CHECK FAILED: verdict does not re-derive** rc1 |
| 抓旧（日期被改） | 副本改 `evidence_cutoff=2026-11-20` 后 `check <副本>` | **STALE: face priced 2026-11-20, panel now 2026-12-07** rc1 |
| 确定性 | 同输入二次 replay（写进面的 `determinism` 块） | max dev **0.000e+00** |

两张篡改夹具入 `results/_quarantine/20261208-0620_r2595_hysteresis_tamper/`，`results/` 不残留可被误读的假面。

## 三、自捕（本轮自己抓到并修掉）

1. **自检 L2 的期望值写错了**——我把「死区内在带里保持状态」的期望串写成上一步的结果，第一次跑就 FAIL。
   修的时候顺手把这条腿改成**同一串输入在「有带」与「空带」下读出不同的状态**，否则 L1 与 L2 永远同值、等于没测。
2. **`band_verdict_for()` 读错键**——cells 里写的键是 `state_flips`，函数却取 `flips`，于是首跑印出
   `band=FLIPS_UNKNOWN`。已改成 `state_flips` 优先、`flips` 兜底（自检 L9 直接钉这个函数）。
3. **卡片里两个 `%%` 漏了格式化**（「前 20%%」），以及**首版把 22.32 / 20.99 / 25pp 这些数字写死在文案里**——
   「成本省 30%」「回撤更浅多少」「几条宽带走崩」现在全部从 cells 现算，卡片的每一个数字都能被 check 重推（r2146 判例）。
4. **`check` 会把整张表打到 stdout**——冒烟调用它时污染转录。已在 check 里用 `redirect_stdout` 包住 build，
   只留一行判词。

## 四、本面不说什么

不签参数推荐、不进试验台账、不写 SEED、不动父面旋钮。8 格共用同一份面板（不是 8 次独立检验）；
收盘价空间、现金零收益、无冲击模型——与父面同口径，不是可成交收益。死区只改权重路径，
所以本面量不出「换一个选券器」或「换一条溢价线（q/L）」的价值，那是另两张面上的问题（r2590 已量后者）。
