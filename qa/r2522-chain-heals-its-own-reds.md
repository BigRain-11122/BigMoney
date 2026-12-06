# r2522 — 两条被判「永久红」的面今天被治好（bm-c, 2026-12-06）

## 0. 结论

| 面 | 之前 | 现在 | 证据 |
|---|---|---|---|
| 书页 `docs/live_book/LIVE-BOOK-20261204.json` | 比它引用的 29 张面旧，链每轮付 40s 后仍 rc3（数周） | **68/68 全新鲜，rc0** | `Tools/probe_book_page_inputs.py check` |
| `results/basis_timing_control.json` | cutoff 停在 2026-12-02；check 印 `CHECK FAILED: 27 problem(s)`（rc1，链永不付钱） | **cutoff 2026-12-04，CHECK OK** | `scripts/basis_timing_control.py check` |
| `results/paper_basis_timing_cash.json` | 同上，71 行 | **cutoff 2026-12-04，OK** | `scripts/paper_basis_timing_cash.py check` |

## 1. 书页：check 在报警，写手按设计不写

`Tools/probe_book_page_inputs.py run` 原来只会调 `etf_book_ceo_page.py run`。而 `run` 的
门是「今天有 bar 吗」：今天 2026-12-06、pricing day 2026-12-04、那天的页已经在盘上 →
打印 `no new bar ... nothing written` 并返回 **0**。于是：

* check 说「页面比 29 张输入旧」→ 链付钱 → 写手返回 0 什么也没写 → 下一轮照旧。

两条腿各自都对，合起来是一个**修不了的环**（r1850 里最贵的一种）。

修法：写手口令从漂移类型推出，而不是硬编码。

    writer_command(rc, lines):  STALE  -> "rebuild"   # 就地重画同一天，不发明新读者日
                               缺页   -> "run"       # 正常的 bar 落地面

`rebuild` 是写手自己的模式（L12218：`no new bar; rebuilding the pricing-day page … in place`），
它写的是 `_out_day = _asof`，指针 `latest.json` 不动，所以没有任何日期会漂移。

* selftest **14/14**（新增三条：STALE→rebuild、缺页→run、已新鲜→run）
* 真跑 **49s**，页面重建后 `OK … at least as new as all 68 faces it quotes`
* 写手返回 0 但页面仍旧时，`run` 现在自己复判并返 **3** —— 不再让 0 冒充成功

## 2. 两条 basis 面：把「换了日子」印成「坏了」

两张面都是 2026-12-02 定的价，面板已经走到 2026-12-04，于是 27 / 71 行数值全动了。
原来的判词是：

    verdict = "STALE" if stale and len(stale) == len(problems) else "CHECK FAILED"

只有「所有问题都是 cutoff/缺件」才算 STALE；而当面板前进时，数值必然一起动，
于是永远落进 `CHECK FAILED`（rc1）。r1850 的合同是**只有 STALE 才配拿到重算**，
所以两张面冻在 12-02，链每轮照红。

修法（两脚本同一把尺）：

    drift_verdict(problems):
        cutoff 动了          -> STALE   （一个输入换了值，下面的行当然都不同）
        同 cutoff 数字不等   -> CHECK FAILED （真的自我矛盾，r1934 反面）

* 复判：27 行 / 71 行仍然逐条印出来（断言没有放宽），只是**第一句话改成 STALE** 并说明原因
* 真跑重算：2s / 4s → 两面 cutoff 2026-12-04，`CHECK OK` / `OK: 4 products … CASH_LEG_MOVES_THE_VERDICT`

## 3. 本轮的真红（如实记，未修）

* `lane_source_truth` rc3：moneyflow 车道 `EGRESS_LEVEL_BLOCK`（六族 × 全 egress 被本 IP 拒绝），
  面板 2026-11-20 vs 官方 2026-12-04。**无本地重试可救**，等出口/源变化。
* `fundamental` rc2：`update_fundamental` 对 sina 读超时（`Read timed out (read timeout=15)`），
  源侧故障，非代码缺陷。

## 4. 链

`s6_chain_resume run --round 2503` 收完最后一片：**481/481**，verdict `COMPLETE_WITH_RED`。
resident_red 8 条中：4 条是 2503 当时的读数（`regime_cap_*`/`live_usage_day_words`，已在
2510/2522 复验绿）、`book_page_inputs` 本轮修好、两条 basis 本轮修好、余两条即上文真红。
