# 同一根 bar，印了两次——差的是环境变量

generated 2026-11-29T04:14:25+08:00 | 证据截止 2026-11-27 | 判决 **MODE_IS_THE_RESTATEMENT**

上一面（`paper_ledger_restatement_audit`）把伤口量出来了，也写下了自己的盲区：
「账本自带没有成交流水，所以这张面只报口袋，从不报原因」。

原因是这一行：

```
mode = os.environ.get("BIGMONEY_REGIME_GUARD", "shadow")
```

`shadow`＝只记录（默认，任何没设变量的运行都走这条）；`enforce`＝从 2026-10-01 起把 YELLOW 日的开仓减半、RED 日不新开。
而 `paper_run` 每次都从建仓日**全窗重放**。所以忘记设变量＝用另一套仓位规则把整段历史重算一遍，已发布的 bar 就跟着动。

本轮模式的直接读数：窗口内 **30 个 YELLOW 执行日、0 个 RED 执行日**（universe 48）。

## 六本书：两种模式 vs 两个真实印刷

| 交易员 | 已提交（HEAD） | 盘上（重写过） | 重述 | shadow 重放 | enforce 重放 | 配哪边 | 判词 |
|---|---|---|---|---|---|---|---|
| COMPOSITE-CE-01 | 982,830.47 | 979,634.08 | -3,196.39 | 979,634.08 | 982,830.47 | shadow=盘上 + enforce=已提交 | ATTRIBUTED_TO_GUARD_MODE |
| COMPOSITE-CE-02 | 977,953.38 | 966,466.47 | -11,486.91 | 966,466.47 | 977,953.38 | shadow=盘上 + enforce=已提交 | ATTRIBUTED_TO_GUARD_MODE |
| DROUGHT-CE-01 | 994,450.43 | 988,900.87 | -5,549.56 | 988,900.87 | 994,450.43 | shadow=盘上 + enforce=已提交 | ATTRIBUTED_TO_GUARD_MODE |
| ENGULF-CE-01 | 988,834.31 | 977,668.61 | -11,165.70 | 977,668.61 | 988,834.31 | shadow=盘上 + enforce=已提交 | ATTRIBUTED_TO_GUARD_MODE |
| NEEDLE-DE-01 | 1,000,000.00 | 1,000,000.00 | — | 1,000,000.00 | 1,000,000.00 | shadow=盘上 + enforce=已提交 + shadow=已提交 + enforce=盘上 | MODE_INVISIBLE_NO_POSITIONS |
| VOLATILITY-CE-01 | 990,675.40 | 987,835.14 | -2,840.26 | 987,835.14 | 990,675.40 | shadow=盘上 + enforce=已提交 | ATTRIBUTED_TO_GUARD_MODE |

合计：**5 本重述 / 其中 5 本由模式解释 / 被改写的权益 -34,238.82**。

**成交侧的指纹**：两种模式之间共 20 处成交不同，其中 **20 处是「同一个开盘价、手数恰好一半」**（`_enforce_mask` 的 YELLOW 减半），价格被改动的只有 0 处——所以这些差异不可能是行情面板修订，只能是仓位规则。

读法：一份「盘上」打印是 shadow 重放，一份「已提交」打印是 enforce 重放——**两个历史都由今天的面板逐分复现**，所以价格面板没动过，动的只是仓位规则。若只有一边能配上，这张面会印 PARTIAL 并拒绝归因。

## 被改写的月份与成交

- **COMPOSITE-CE-01**：2026-10（-0.0167 → -0.0134）、2026-11（-0.0047 → -0.0048）；成交 7 → 7 笔，成交价/量不同 2 处
  - 2026-11-10 513500：shadow 2.6550 x 70869.08 → enforce 2.6550 x 35434.54
  - 2026-11-12 513100：shadow 2.2480 x 82933.22 → enforce 2.2480 x 41466.61
- **COMPOSITE-CE-02**：2026-10（-0.0207 → -0.0164）、2026-11（-0.0138 → -0.0064）；成交 17 → 17 笔，成交价/量不同 5 处
  - 2026-11-04 513100：shadow 2.1850 x 53157.19 → enforce 2.1850 x 26578.59
  - 2026-11-09 513520：shadow 2.0460 x 52290.75 → enforce 2.0460 x 26145.37
  - 2026-11-12 159980：shadow 2.0500 x 55649.32 → enforce 2.0500 x 27824.66
  - 2026-11-12 513100：shadow 2.2480 x 52943.80 → enforce 2.2480 x 26471.90
- **DROUGHT-CE-01**：2026-10（-0.0157 → -0.0078）、2026-11（0.0046 → 0.0023）；成交 4 → 4 笔，成交价/量不同 4 处
  - 2026-10-16 512400：shadow 1.5280 x 60753.34 → enforce 1.5280 x 30376.67
  - 2026-11-02 512400：shadow 1.3970 x 65876.15 → enforce 1.3970 x 32938.08
  - 2026-11-05 512400：shadow 1.4800 x 23929.17 → enforce 1.4800 x 11964.58
  - 2026-11-06 512400：shadow 1.4500 x 47858.34 → enforce 1.4500 x 23929.17
- **ENGULF-CE-01**：2026-10（-0.0270 → -0.0135）、2026-11（0.0048 → 0.0024）；成交 7 → 7 笔，成交价/量不同 7 处
  - 2026-10-28 512480：shadow 0.7820 x 119331.74 → enforce 0.7820 x 59665.87
  - 2026-10-30 515000：shadow 0.9370 x 94696.97 → enforce 0.9370 x 47348.48
  - 2026-11-02 512480：shadow 0.7290 x 127226.46 → enforce 0.7290 x 63613.23
  - 2026-11-05 512480：shadow 0.7600 x 68775.79 → enforce 0.7600 x 34387.90
- **VOLATILITY-CE-01**：2026-10（-0.0060 → -0.0045）、2026-11（-0.0030 → -0.0016）；成交 7 → 7 笔，成交价/量不同 2 处
  - 2026-11-19 159980：shadow 1.9280 x 46882.33 → enforce 1.9280 x 23441.16
  - 2026-11-20 510050：shadow 2.8520 x 34530.39 → enforce 2.8520 x 17265.19

## 修哪里（本面不下手，只点名）

1. **账本的身份要含模式**：`capital` 块已有 `regime_guard.mode`，但没有任何规则阻止同一 (book, cutoff) 用不同模式再印。最小改法＝`live.paper` 写盘前读回旧件的 `regime_guard.mode`，模式不同则**拒绝覆盖已发布 bar**并在旧件写 `restated_after` 记录（同 r2231 建议）。
2. **默认值不该改变账本**：`shadow` 作默认是对的（无变量的机器零行为变化），但既然是「零行为变化」，它就不该产出与 enforce 不同的净值。正解＝模式写进交易员的已注册状态（`firm/traders/*.json`），运行环境只能读，不能改。
3. **读者面**：`strategy_scorecard` 等读者只要晚于账本一次重述就是 STALE-COPY（r2231 已量），驱动清单在 `Tools/stale_face_drivers.py`。

## 没有回答的问题

- This prices the MODE, not the policy: whether enforce is the right rule belongs to REGIME_GUARD s3 / T-21.
- shadow is the shipped default on purpose; the defect is that the ledger's identity does not include the mode, so a default and a deliberate choice print two books under one name.
- A book with no open positions cannot show the mode (sizing scales nothing); it is reported MODE_INVISIBLE, never counted as agreement.
- Both historical printings being reproduced from TODAY's panel is what rules out a price-panel change; if only one pairs, the cause is mixed and this face refuses the attribution.
- anchor_gate is reported, not applied: a book whose anchor drifted would not be rewritten by live.paper, so its disk number is old for a second reason.
