# 票面 β 交付不足：是估计算错，还是权限规则本身（r2538）

口径：同一批网格点、同一批前瞻窗（H=60/250），只换「用哪个 β 读数定 k」这一件事。

- 判词：**MIN_POLICY_IS_THE_GRADED_BETA_AND_IT_IS_NOT_THE_SHORTFALL**
- 依据：min-of-readings issues exactly the graded-book k on 100% of points; swapping to the rule's own reading buys only 0.7854pp of a 8.0542pp shortfall. The policy is not where the beta went -- every long-window reading over-states this book because the book itself has drifted toward bonds (only 2.7 independent forward windows: a reading, not a verdict, r2520)

| 政策 | β0.20 平均误差 | 命中 ±2pp | 长期欠交占比 |
|---|---|---|---|
| `rule_only` | -0.0727 | 15% | 62% |
| `graded_universe` | -0.0805 | 18% | 65% |
| `graded_window` | +0.0293 | 0% | 59% |
| `min_of_readings` | -0.0805 | 18% | 65% |
| `median_of_readings` | -0.0379 | 3% | 59% |
| `graded_window250` | +0.0575 | 6% | 53% |
| `graded_window500` | +0.0605 | 3% | 56% |

- 有效独立窗：2.72（点数 × 网格 / 持有期，r2520）
- graded universe 成为最大读数（即决定 min k）的占比：1.0

## 窗口族：长窗能不能直接降级（r2546）

- 判词：**LONG_WINDOW_DIFFERS_BUT_NEVER_BINDS**
- 依据：250/500 average +0.0590, 756 +0.0293 (2.97pp apart); 756 sets the order on 0.0% of points -- demoting it moves no order today

| 读数 | β0.20 平均误差 |
|---|---|
| `graded_window250` | +0.0575 |
| `graded_window500` | +0.0605 |
| `graded_window` | +0.0293 |

- 谁在定仓（各读数成为最大 β 的占比）：{"graded_universe": 1.0}

- 降级不等于改准：β0.20 上 250/500 平均 +0.0590、756 是 +0.0293，两者都是正号（实际到手的 β 高于票面），250/500 偏得更多（差 2.97pp）——换口径只换标签，不换来更贴票面的仓。
## 怎么读

`min over readings` 在算术上就是「目标 β ÷ 表上最大的 β」，所以它给出的 k 永远不大于任何单一读数给出的 k。表里最大的读数常常来自 graded 书（不含 crossborder），而台面持有的是 published 书——用一本不持有的书的高 β 去给持有的书定仓，欠交付是结构性的，不是估计器精度问题（r2537 已证换估计器无效）。

## 边角

- achieved beta = k * realised beta over the forward window: this measures where the ORDER lands, not the estimator's forecasting skill (r2537 does that half).
- the book held never changes across policies -- only the reading that sizes it does, so every difference below is a policy difference.
- min-of-readings divides the target by the largest beta reading by construction; that is an identity, not an empirical finding (see binding_share).
- k is clipped at 1.0 (de-risking only): a tier whose beta is below its target cannot be leveraged up, so beta 0.50 is physically unreachable on this book.
- forward windows overlap on this grid; effective_independent is the honest count (points * step / horizon, r2520).
- realised beta uses forward data by construction -- post-hoc evaluation, never a signal. Survivor bias in the panel is unchanged from the book's own disclosures.
- the 250/500 window arms are extra rulers on the same points; min/median keep the rule's own four readings, so adding an arm cannot move the order (r2386).
- binding_counts reports which reading was largest on each point -- a reading that never binds can be demoted without changing a position (r2546).

