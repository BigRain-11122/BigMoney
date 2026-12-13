# 「永久红」的个数是尺子造出来的：8 → 0

> 面：`results/chain_contract_word_audit.json` ｜ 脚本：`scripts/chain_contract_word_audit.py` ｜ 轮：r2841 ｜ 2026-12-13

## 一句话

上一版这张面印「317 条写手腿里有 8 条永久红」，逐条查完：**1 条是写手已经治回的旧读数，7 条是这张面自己只肯等 60 秒**，最后漏出来的第 8 个是**审计在给自己打分**。同一个问题、同一棵树，换一把对的尺子之后永久红是 **0**。

## 三步拆解

| 印出来的 | 真相 | 证据 |
|---|---|---|
| 8 条 PERMANENT_RED | 其中 7 条 rc=124 `TIMEOUT after 60s` | 面 2026-12-13T14:44 版；链给这些腿的预算是 `DEFAULT_LEG_TIMEOUT=900`，`r2837` 现场量过 `etf_book_brake_sensitivity` 要 67.9s |
| `astock_veto_coverage_noise` CHECK FAILED（1030 vs 4996） | 写手在 15:08 已重建，此刻 check rc0 | `OK cutoff 2026-12-11 == veto face cutoff, eligible names 4997 agree … 1 name(s), under the list's own granularity` |
| 新一版里唯一那条红 `chain_contract_word_audit` | 审计──deep 扫的时候探了自己那条链腿，腿上读到的是**本次运行还没写出去**的旧面（31 候选），与当场算出的 30 不一致 | 首行 `{"ok": false, "problems": ["n_candidates re-derives to 30, face says 31"]}` |

判定：**「我没等够」被印成「它永远不会自己好」，「我正在写这张面」被印成「这张面自相矛盾」**——两条都属于 r1850/r2381 家族：自称的判据只重算了它自己。

## 修法

1. **探测时钟改用链自己的预算**（`budgets_from` 读 `LEG_TIMEOUT`/`DEFAULT_LEG_TIMEOUT`，不手抄），超时从 `PERMANENT_RED` 单独升格成 `UNPROBED_TIMEOUT`——「我不能判」必须是一个判词，不能落进「有事」。
2. **单腿上限 `PROBE_CAP=75s` + 续跑台阶**（75→150→300…），慢腿不许站在 200 条没人看过的腿前面。
3. **`mark_self()`：审计不给自己那条链腿打分**（`SELF_NOT_PROBED`）；那条腿仍由链在本面写出之后跑 check。
4. 读数落盘 `results/_word_audit_progress.json`（带 LEGS 表摘要 + 脚本摘要），被杀掉的一轮不再白付。

## 复导读数（--deep，317/317 全部探到）

```
n_legs 579 | n_writer_legs 317 | n_candidates 30 | n_probed 317 | resumed 316
CURRENT 300 | WORD_APPEARS_AT_RUNTIME 12 | UNPROBED_TIMEOUT 4 | SELF_NOT_PROBED 1
n_permanent_red 0 | verdict STRUCTURAL_RISK_ONLY
```

四条 `UNPROBED_TIMEOUT`（`industry_neutral_reversal_panel` 66s / `etf_book_vol_window_phase` 5s / `face_input_pin_census` 75s / `etf_book_brake_sensitivity` 23s）是「这轮没等到」，不是缺陷；下次轮到时预算按台阶升一倍，属于观察面。

## 验证

- `--selftest` **13/13**（新增 L12：审计自己的腿不进判决；L3 已钉「超时不是判词」；L3b 钉「时钟取自链的预算」）
- `run --deep` rc0；`check` rc0 `{"ok": true, "problems": [], "moved_inputs": []}`
- 面内每行带脚本摘要：脚本一改，live 列立即 STALE（可重生，不会永久冻住）

## 这张卡不回答什么

- 不判那些面算得对不对：`CURRENT` 只说此刻绿。
- 源码里有 STALE 不等于运行时一定印（词可能在别的分支）——所以 live 列必须带摘要。
- 只查 `Tools/s6_chain_bmc.py` 的 LEGS 表；冒烟腿与人工面不在射程。
