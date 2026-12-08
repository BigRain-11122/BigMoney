# QA — 名字腿的漂移 / 省费分解（r2642）

**对象**：`scripts/etf_book_capacity_cash_vs_names.py`（schema `etf_book_capacity_cash_vs_names/2`）
**产出**：`results/etf_book_capacity_cash_vs_names.json` · `research/ETF_BOOK_CAPACITY_CASH_VS_NAMES.md`（读数四）
**证据截止**：2026-12-08（1,548 只名字，翻转修 169 处）

## 验收清单

| # | 判据 | 证据 | 结果 |
|---|---|---|---|
| 1 | 自检全过 | `--selftest` | **23/23 PASS**（原 18 条 + L1b/L9/L10×2/L11×2/L12 共 7 条：闸门关时 fullfee 腿 == plain 逐点；紧闸门名字分解闭合 ≤1e-12；fee_saved ≤ 0 且非零；闸门关时漂移与省费双零；fullfee 曲线夹在 partial 与 plain 之间） |
| 2 | 主面可跑 | `run` | rc0 · 193.6s · 12 格（2 书 × 6 档）全出 |
| 3 | 面自校验 | `--check` | **CHECK OK**：12 格三层闭合（drift + fee_saved == names，残差 0.00e+00）、fee_saved 无一为正、verdict 全部由自身 cash share 导出、两书复现 r2572 runner |
| 4 | 回归对照 | r2641 vs r2642 同格 | cash / names 两列逐格**不变**（N5 2,000 万 1.947/5.465、N35 0.220/3.889），新增的只是分解——底层引擎与口径未动 |
| 5 | 身份断言 | `identity` 块 | `gate0_fullfee_matches_plain=true`（同名字同费 → 与平账腿重合）；`matches_r2572_runner=true`（两书六档全过） |
| 6 | 限制披露 | 面 `limits` 与文 §口径 | 分解是曲线级（年化减年化）不是逐 bar 归因；逐 bar 对数恒等式仍只在 cash+names 两层闭合（r2641 口径）；省费按平账费率定价，真实交易台在小额上未必拿得到同一费率表 |

## 读数（公司闸门 2,000 万）

- N5：名字腿 5.465pp = 漂移 **+7.354pp** + 省费 **−1.889pp**（漂移是印刷值的 **135%**）
- N35：名字腿 3.889pp = 漂移 **+4.649pp** + 省费 **−0.760pp**（**120%**）

判词沿用 r2641 的 **NAMES_DOMINANT**（verdict 由 cash share 导出，不受本次分解影响）。

## 未验证（如实）

1. 省费是「若 partial 书按平账费率再付一遍」的算术，不是可执行的费率差套利；
2. 同名字满仓是 rescale，不含杠杆可得性与规模成本；
3. 面板沿用 r2572 的幸存者池，幸存者偏差与书同罪；
4. 逐档漂移/省费随样本推进而变（r2641→r2642 面板未动，故同格逐位一致；下根新 bar 后需重跑）。
