# QA — 拿不住的人要为自己那条规则付多少钱（bm-c r2334·contention / 只落新增文件面）

轮号：bm-c r2334（`Tools\repo_write_contention.py` rc=3 CONTENTION：两个对端交互宿主 pid=52748 / 85600 在 22:03–22:06 动过共享面，另有 10 个 peer-only 写面；本轮按 r1907 只落新增文件，未改共享面、未重跑 S6 链、未重注册任务）
本面：`scripts/etf_book_holder_patience.py` + `results/etf_book_holder_patience.json` + `research/ETF_BOOK_HOLDER_PATIENCE.md`

## 本轮主张（一句话）

把这本书的冻结路径塞进一个「跌过自己高水位 X% 就赎回」的读者手里：**被触发过的每一条规则都在扣钱**，而读者最可能画的 −10% 线（就在书自己印的 −10.21% 旁边）只触发一次——不回来 −6.56 pp/年、一个月后回来 −0.73 pp/年、等书创新高回来 −0.11 pp/年。更「安全」的 −5% 线不是安全带：7 年里触发 11 次，年化 −4.17 pp，且**最深回撤反而更深**（−14.49% vs 机械持有 −10.21%）。

## 证据（lag0＝已发布口径，evidence cutoff 2026-11-30，1538 names × 1673 bars）

| 规则 | 触发线 | 触发次数 | 赎回 bar 占比 | 读者年化 | 与机械持有的差 | 读者最深回撤 |
| --- | --- | --- | --- | --- | --- | --- |
| hold（机械持有） | — | — | — | 11.37% | — | −10.21% |
| stop5_cool21 | −5% | 11 | 12.9% | 7.20% | −4.17 pp | −14.49% |
| stop5_newhigh | −5% | 12 | 11.1% | 7.71% | −3.66 pp | −14.75% |
| stop5_never | −5% | 1 | 99.1% | −1.03% | −12.40 pp | −8.30% |
| stop10_never | −10% | 1 | 31.9% | 4.82% | −6.56 pp | −10.21% |
| stop10_cool21 | −10% | 1 | 1.3% | 10.64% | −0.73 pp | −11.67% |
| stop10_newhigh | −10% | 1 | 0.1% | 11.26% | −0.11 pp | −10.21% |
| stop12/15/20 全族 | −12%…−20% | 0 | 0% | 11.37% | +0.00 pp | −10.21% |

- 20 条规则里 **8 条被触发过**（触发过的全部为负差），12 条（−12%/−15%/−20% 四族）**一次都没触发**——「没触发」等于读者没有这条规则，不是「规则赚了钱」。
- 判词 `EVERY_RULE_IN_THE_GRID_COSTS`（差 > 本司 30bp 免费线）。
- **换成交口径不变**：lag1（次日开盘·可执行）机械持有 10.35%/最深 −9.86%，4 条被触发，判词同为 `EVERY_RULE_IN_THE_GRID_COSTS`。结论不靠成交口径撑着。

## 复现（本轮真跑）

```
python scripts\etf_book_holder_patience.py selftest   # 16/16 PASS
python scripts\etf_book_holder_patience.py run        # rc 0，输出 results\_r2334_holder_patience.out.txt
python scripts\etf_book_holder_patience.py check      # rc 0：control reproduced / 20 rules × 2 calibers / page==face
```

控制臂：重建 `nobond_vt08` lag0 年化 **0.113747** vs 已发布 `results\etf_nobond_vt.json` 印 **0.1137**，同一截止日 2026-11-30，差 **0.0047 pp**（容差 0.10 pp）→ `CONTROL_REPRODUCED`。

## 负控（必须会红，三条均实测）

| 负控 | 动作 | 结果 |
| --- | --- | --- |
| 算术 | 把 `lag0/stop5_cool21.gap_pp` 改 +5.0 | CHECK FAILED：`gap_pp 0.8298 != follower-hold −4.1702`，并连带抓出判词与网格不符 → rc 3 |
| 页面 | 把 `evidence_cutoff` 改成 2026-11-27（页未重渲染） | CHECK FAILED：`DOC_DRIFT line 2 … cutoff 2026-11-30 != … 2026-11-27` → rc 3 |
| 上游漂移 | 把面里记的 `control.published_cagr` 改 0.1050（模拟上游改数） | rc 3，且 **STALE 分支确实说话**：`upstream nobond_vt08 cagr 0.1137 != face-recorded 0.105 (STALE)` |
| 复原 | 三次均从 `%TEMP%` 备份还原 | `CHECK OK`，rc 0（面与页逐字一致） |

## 诚实边界

- **+0 trials**：这不是新策略/新格/新试验——它把一条已发布的冻结路径塞进读者的状态机里重放；试验台账与判据面一个数没动。
- 止损按当日收盘赎回、冷却期满按当日收盘满仓回来；真实赎回有到账延迟与申赎费，两边都没算，方向不明。
- 赎回期间按 0% 现金收益算（真实货基 1~2%/年），这一条**对止损规则有利**；即便如此它们仍全部为负差。
- 读者高水位从第一根 bar 入场算；换入场日触发次数与深度都会变——本面不做全起点分布，只报这一种。
- 池子=今天的 ETF 名单（幸存者偏差），与其它 ETF 面同源；同一批 K 线的多种切法，不是多次独立实验。

## 本轮未做（如实）

- S6 全链 429 腿**未跑**（CONTENTION：共享面正在被对端重写，跑链条会与在飞的 refresh 抢面）。
- 全量冒烟未跑（~1130s，同因）；最近一次全量冒烟仍是对端 21:11 的 `results\_smoke_bmc_r2325.out.txt`（768/820 PASS）。
- 任务面（S7）：未重注册循环任务/看门狗（对端轮体在飞，重注册会掐断在飞轮）。
