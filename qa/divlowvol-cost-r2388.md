# QA · DIVLOWVOL 前向实绩页接上换手成本（r2388 · bm-c）

## 本轮要答的问题

前向实绩页的 `caliber.cost` 一直写着 **"none applied (this is a readout of the published list, not a backtest)"**，
而 judged 面（`research/FUND-DIVLOWVOL-P2.md` §成本口径）是扣成本的。同一支策略，两张面一个扣一个不扣，
读者看前向页就会把「毛收益」当成「赚到的钱」。

## 改了什么（单源，不新增常量）

1. `scripts/divlowvol_live_track.py` 新增 `_cost_rates_bp(code)`：费率来自
   `knowledge.cost_spec.x1_side_rate / x1_sell_side_rate`，**按代码路由** `knowledge.rules.fee_schedule_for(code)`
   （股票 = 买入侧 13.141bp、卖出侧 18.141bp，多出来的 5bp 是只在卖出侧收的印花税）。
2. 新增 `cost_block(picks, holdings)`：从**名单自己**读它这次的换手（`turnover.added/removed/n_held`），
   买腿按买入费率、卖腿按卖出费率加权 → `drag_bp`。
   - `scenario=ROTATION`：名单记了自己的换手（正常态）。
   - `scenario=FRESH_ENTRY`：老一代名单没记换手 → 按「整本 100% 买入」定价（上界），并写明原因，**不记 0**。
3. 面新增 `portfolio_ret_net_pct / excess_net_pp / style_excess_net_pp`，两条尺子保持毛口径
   （`cost.basis` 写明「只收袖面」，所以净超额是保守读数；三条腿都扣会让成本从超额里抵消、把袖面的账单藏起来）。
4. `_payload` 把两个 net-excess 键与 benchmark 一起排除在字节核外（它们随采集器增长而移动）。
5. `scripts/ceo_live_usage.py` 新增 `_divlowvol_cost_line()`，在三条前向实绩分支后各印一行；
   原来那句「机械读数·**未扣成本**·不构成新判据」改为「机械读数·不构成新判据」，因为成本现在印在下一行。

## 实测读数（可复跑）

上一代名单（as_of 2026-11-27，11-30 进、12-01 标，2 个交易日）：

| 项 | 毛 | 扣成本 |
|---|---|---|
| 名单 20 只等权 | **-0.1782%** | **-0.2721%** |
| 对全市场等权（5213 只 -0.9604%） | +0.7821pp | **+0.6883pp** |
| 对低波半区（-0.3056%） | +0.1274pp | **+0.0335pp** |

换仓成本：卖 30% × 18.141bp + 买 30% × 13.141bp = **9.3846bp = 0.0938pp**。
即：2 个交易日里 +0.78pp 的全市场超额有 0.09pp 是换仓成本，而 +0.13pp 的风格超额只剩 +0.03pp。

毛收益逐位不变（-0.1782 / -0.9604 / -0.3056 与本轮前归档面一致），只增不改。

## 门（每条都跑过，负控在位）

| 门 | 结果 |
|---|---|
| `divlowvol_live_track selftest` | **28/28 PASS**（新增 6 腿，r2386 前是 22） |
| ↳ 负控 1：名单不记换手 | `scenario=FRESH_ENTRY`、`drag_bp==fresh_entry_bp>0`、带 `why`（不是 0） |
| ↳ 负控 2：股票卖腿 | `sell_bp - buy_bp == 5.0bp`（印花税只在卖出侧） |
| ↳ 负控 3：换手 50%/50% 的合成名单 | `drag == 0.5*buy + 0.5*sell`（不是 `2*t*one_rate`） |
| ↳ 负控 4：净值恒等 | `net == gross - drag`、`excess_net == net - 毛尺子` |
| ↳ 负控 5：页面不许再印 "none applied" | 印出 `9.38bp` |
| ↳ 负控 6：还没开跑的页 | 印成本口径、不印任何带符号的数（`%+` 不出现） |
| `divlowvol_live_track run` + `check` | rc0（当代名单 AWAITING_FIRST_BAR） |
| S6 `--only=divlowvol_live_track,divlowvol_live_track_check` | **2/2 rc0**（17.7s / 18.1s） |
| `ceo_live_usage --selftest` | 本轮 4 条新腿全 PASS；**1 条既存红**（见下，HEAD 版本复现一致） |
| `ceo_live_usage run` | 页已重建，`docs/live_usage/LIVE-2026-12-02.md` 印出成本行 |

## 既存红（本轮不修，已用 HEAD 版本复现确认不是本轮引入）

`ceo_live_usage --selftest` 的 `risk tape agrees with daily report §九 (cross-face parity)`：
风险带=zt 四面板，写者是 **bm-a 车道**（本机诚实 no-op），而日报 §九 是当日 15:01 生成的——
本机 zt 池的 cutoff 跟不上当天的日报，奇偶性必然对不上（r1850「LOCAL_COPY_BEHIND」同族）。
HEAD 版本在同一棵树上跑出同一条红，故与本轮改动无关。

## 未做（如实）

- 全量冒烟（约 950s）没跑，只跑了两个脚本的 selftest；
- 全量 S6 链（446 腿，约 3.8h）没跑，只跑本车道 2 腿；
- 归档面 `tracks/TRACK-2026-10-19.json` **没有**回填成本块：用今天的面板重推会把它印成
  -4.1144%（原发布 -4.1153%），因为 qfq 期间被除权事件重定基——已冻结回原值，不回写历史；
- 12-02 个股 bar 未落（astock_daily 停在 12-01，bm-b 车道），新一代名单的第一次读数仍未开跑，不造数。
