# QA 卡 · cb_print_locked_exit（r2281）

面：`scripts/cb_print_locked_exit.py` → `results/cb_print_locked_exit.json`
研究页：`research/CB-PRINT-LOCKED-EXIT.md`
cutoff：2026-11-27（面板 `data/cb_panel.csv.gz` 25,443,562 B）

## 这条面回答什么

r2280 的「拒绝死价 -0.41pp」是否建立在「冻结名可按冻结价卖出」这条只作用在一侧的虚构上。
答案：是。把出场侧也还原成「没成交就卖不掉」后，同一比较变成 **+0.28pp**，方向翻转；幅度仍在 ±1pp 忽略带内，故判词 `HONEST_EXITS_DO_NOT_MOVE_THE_HYGIENE_VERDICT`。

## 验收（逐条，全部本轮实跑）

| # | 项 | 结果 |
|---|---|---|
| 1 | `python scripts\cb_print_locked_exit.py --selftest` | **24/24 PASS**（判词三分支+锁词三分支；合成面板冻名被卖/被锁两态；只锁 C0；锁真的改变账面钱；锁窗内冻名确实冻结；放出样本带收益；缩量计数；未锁臂复现 r2280 环 cagr 到 1e-12；闸判据同源；check 在临时副本上五种红） |
| 2 | `python scripts\cb_print_locked_exit.py --check` | **rc0**（`locked_delta=+0.28pp  pub_delta=-0.41pp`） |
| 3 | 控制线①：重放已发布格（n=20/r=20/10bp） | `abs_diff cagr=0.0 / sharpe=8.9e-16 / maxdd=3.3e-16 / vol=1.4e-17`，tol 1e-9 → **ok** |
| 4 | 控制线②：与 r2280 自己那两本逐位对位 | `compared=true, ok=true`，`diff` 全 0（同 cutoff） |
| 5 | 负控①（真实面副本改 `delta_buy_rule_locked.cagr_pp` +0.01） | **rc3 `CHECK FAILED ...`**，且**不含** STALE 字样（r1850/r1934 合同） |
| 6 | 负控②（真实面副本改 `data.panel.bytes_bytes` +1） | **rc3 `STALE panel bytes/mtime moved ...`** |
| 7 | 资金规则不变量 | 未锁臂缩量事件 **0/0**；锁臂 21（C）/48（D）逐笔在面内 |
| 8 | 锁仓账不变量 | 未锁臂 `blocked_events` 必为 0（check 红条款）；锁臂 `max_stuck_share ∈ [0,1]` |
| 9 | 无后视 | 判据只用 `date <= bar`（复用 `cb_print_freshness_gate.measure` 的窗口语义；r2279 自检已钉） |

## 记账面

- 四本书：A 7.42/0.764/-22.59/10.07、B 7.01/0.716/-23.26/10.23、C 7.37/0.762/-22.03/10.02、D 7.65/0.771/-23.22/10.28
- 差：`B−A = -0.4118pp`（= r2280）、`D−C = +0.2819pp`、`C−A = -0.0530pp`；`sign_flips_between_books = true`
- 2015：`B−A = -8.27pp` → `D−C = +2.39pp`（整条差的一年被抹平并翻向）
- 锁仓：C 23 次/21 个调仓期/0.096 书·年；D 61 次/48 个调仓期/0.248 书·年；放出平均 C -0.15% / D +7.26%
- 交叉印证：A 的冻结名平均占比 **2.71%** = r2280 `parked.mean_share 2.71%`

## 本轮**没有**做（如实）

- 未把「印刷可用 + 出场可得」接进 `cb_book_ticket_floor` / `cb_dual_low`（共享面，rc=3 让路）。
- 未接 S6 链腿（`Tools/s6_chain_bmc.py` 是共享面，rc=3 让路）。
- 面板无成交量：测的是印刷，不是成交。
- 未扫成本网格/换相位：这是流动性记账问题，不是参数搜索；符号可能被换格改掉，机制不会。
- 未把方法论卡并入 `knowledge/METHODOLOGY_ASSETS.md`（共享面让路），正文留在研究页 §2 与本节。
