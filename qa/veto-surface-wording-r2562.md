# QA · r2562 · `astock_veto_coverage_noise` 措辞与 STALE 逃生门

轮次：2026-12-07 r2562（bm-c）
触发：S6 全链本轮实跑，腿 `astock_veto_coverage_noise` 报 STALE，顺带读出该面在**已落定**的 bar 上印假话。

## 缺陷（两处，同一事实）

上游 `results/astock_resid_veto_layer.json` 的 `current.status` 只有三个词：
`orderable`（已落定）/ `no_eligible_names`（已落定、无名字）/ `unsettled_panel`（还在写）。
本面把「不是 `ok`」一律当成「还在写」，于是：

1. `run` 打印：upstream 说 `orderable`，本面仍印 *"this reads a bar still being written, not a finished cross-section"*。
2. `check` 的 OK 注释：`[upstream self-reports orderable: the bar is still being written]`。
3. 更硬的一半：计数缺口（5007 vs 4959）在 `orderable` 下也走 STALE 逃生门 —— 一个已落定的词能买走一次真缺陷。

（r1332 同族：一件事存在两处，只修一处等于没修。）

## 修法

- 新常量 `UNSETTLED_STATUS = "unsettled_panel"`，作为**唯一**判词。
- 只有 `unsettled_panel` 说「还在写」；其余落定词只报词（`orderable` → "a settled word, not an unfinished bar"）。
- STALE 逃生门收紧：计数缺口仅在 `unsettled_panel` 下算竞态（r2536 的善意），落定词下一律 CHECK FAILED。

## 验证

| 检查 | 结果 |
|---|---|
| `--selftest` | **25/25 PASS**（原 23 + 2 负控：落定词不得出现 "still being written"；落定词下的缺口必须 FAILED 不得 STALE） |
| `run` 实跑 | 措辞已改正：`upstream veto face self-reports orderable (a settled word: the bar this reads is finished…)` |
| `check` | **rc0** —— `OK cutoff 2026-12-04 == veto face cutoff, eligible names 5007 agree [upstream self-reports orderable (a settled word, not an unfinished bar)]` |
| 上游前置 | `astock_resid_veto_layer.py` 重算：status 由 `unsettled_panel` 翻 `orderable`，cutoff 日 5179/5184 = 99.9%，verdict `VETO_ADDS_VALUE` |

## 未修的部分（如实）

- 面的 verdict 仍是 `UNMEASURABLE: no well-covered reference day to compare the hole against`（参考日按 `REF_COVERAGE` 选，当日 `n_a=0` 使比较无定义）。这是判据本身的局限，不是本轮措辞缺陷，留给下一轮单独立面。
- 该面的数字仍是「现存标的」票池（幸存者偏差），与同族各面一致。
