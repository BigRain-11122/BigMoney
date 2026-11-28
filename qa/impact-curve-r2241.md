# QA 证据包 — r2241 · bench_impact_curve

**问题**：`bench_basis_capacity`（r2207 面现役）自己写着「impact 按成交量固定份额算，**不是冲击曲线**」，`bench_cmdty_capacity` 同样。于是本书的成本假设（`COST_BP_SIDE = 3.0` bp/边，以及 `basis_timing_perm` 定价时用的 1.5 bp/边）从来没被两件真正决定期货成本的事定价过：**tick** 与 **冲击**。

**面**：`scripts/bench_impact_curve.py` → `results/bench_impact_curve.json` + `research/BENCH-IMPACT-CURVE.md`

## 门（全部实跑，rc 原样）

| 门 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/bench_impact_curve.py --selftest` | **10/10 PASS**（rc0） |
| 实跑 | `python scripts/bench_impact_curve.py` | rc0 · cutoff 2026-11-27 · IC/IM 双面 |
| 幂等对账 | `python scripts/bench_impact_curve.py --check` | **CHECK OK**（rc0） |
| 负控（篡改） | 手改 `by_size[0].total_bp_k03` +0.05 → `--check` | **rc4 并点名 `IC total_bp_k03 @1.0M: 0.310 vs 0.360`**，还原 → rc0 |
| 上游新于面 | `BASIS` mtime 检查 | 触发时打印 `STALE ... re-run` 并 rc3 |

## 结论（钱面）

- 一手 IC：最新价 6,325.2 → 名义 **¥1,265,040**；半价差 **0.158 bp**，冲击(k=0.3) **0.171 bp** → **total ≈ 0.33 bp/边**（全价差档 0.49 bp）。
- 1M 书：最贵一腿 k=0.5 也只有 **0.412 bp/边** → 本书假设 3.0 bp/边 **覆盖**（约 7× 余量）。
- 年化：实测换月 3.9 次/年 → 年成本 **0.024 pp**，占 net carry 4.159% 的 **0.58%**；即便按每月换月 12 次也仅 0.074 pp。
- 冲击追上价差的规模：IC ≈ ¥1,079,671（1.08× 书）、IM ≈ ¥1,705,581（1.71× 书）——一手已略过该线，但两项都在 0.1-0.2 bp 量级。
- 资本门槛独立：1M 书每腿仅 0.79 手（**整手做不了**，一手名义 = 1.27× 书），这是另一面的问题，本面不重定价。

## 自检覆盖的判据（10 腿，含三条负控/结构腿）

- 平方根形状：4× 规模 → 2× 冲击（L1）；**不是线性**：10× 规模 → 3.162×（L8，线性模型会高报 3.16×）
- 零参与率 → 零冲击，且不出现负值（L2）
- k 线性（0.5/0.1 = 5，L3）
- bp→pp 换算复现本书自己的算术：24 边 × 1.5 bp = 0.36 pp（L4）；换月次数线性（L5）
- crossover 回代自洽：把返回的规模代回，冲击 == 半价差（L6）
- tick 半价差恰为全价差一半（L7）
- **配对守卫**：比值 1.5 必须被判非本指数（L9，负控）；IC↔CSI500 中位 0.9958 必须通过同一带（L9b，正控）

## 两枚自捕获（都发生在面出生前，如实留档）

1. **配对错指数（E685 族第三例，紧随 r1788/r2208）**：首版把 IC 与 `sh000300`（沪深300）对照，得到「76 天 |gap|>2%、比值 1.4-1.8」→ 差点写成「面板坏点、σ 被污染 1.5 倍」。IC 是**中证500**期货，正配 `sh000905`：比值中位 0.9958、|gap|>2% 仅 0.42%、σ 147（全史 150）。错配结论完全反转。已固化为 H5 腿 + 面上印比值，下一位读者不能再悄悄换配对。
2. **两个窗口一句话**：`gap_share_pct` 首版对 `j` 尾部 250 天计数、而 σ 对 `ret` 尾部 250 天计算，于是印出「0.8% 的日子基差日跳 >2%」而 σ 窗口内实际被剔 0 根，两读法必然相同——H6 腿就成了空通过。修法：剔除掩码 reindex 到 σ 窗口本身；并把「两读法为何相同」写进面（`readings_identical_because`），防止「相同」被读成「检查跑了」（r2157 沉默被读成达标族）。

## 本机上下文（诚实记录）

- 竞争探针 **rc3 CONTENTION**（同机 interactive 宿主 pid=52748，age 292min，cap_exempt=True；peer 先写 21 个共享面，重叠窗 0）→ 按 r1907/r1927：**本轮只做新增文件面**。未改 `Tools/s6_chain_bmc.py`（该件当轮有 peer 未提交改动）、`smoke_test.py`、任何既有 `results/` 面、`docs/live_usage/*`、`knowledge/METHODOLOGY_ASSETS.md`；未跑 S6 链、全量冒烟、watermark/compute_audit/dualrun（均写共享面）。
- 孤儿面 **0**（`Tools/orphan_face_probe.py`：py_faces 5 / orphans 0 / resident_servers 2）。
- 集团 `decisions.md` 水位本窗未重读（CONTENTION 零触碰，沿用 250,586B sha 79e3083b85c1，承 r2232/r2237 同法）。

## 未做的（不要读成做过）

- **未接 S6 链尾、未加冒烟腿**（两者都是共享面，需 CONTENTION 解除）。
- **未做资金成本**（`idx_fut_carry_funding` 族已有面；本面只到「tick + 冲击」）。
- **未测 k**：k∈{0.1,0.3,0.5} 是文献跨度，不是本面测量值；读者若知自己的成交记录，应以实际成交替换。
- 未做卖方 OI 侧冲击（容量面已在管 OI 上限）。
- 单一 σ 窗口（250 bar）：近期高波动期，σ=193.9 bp 显著高于全史 147 bp；这是「当下成本更高」的诚实读数，不是长期常数。
