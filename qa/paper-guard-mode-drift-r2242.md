# QA 证据包 — r2242 · paper_guard_mode_drift

**问题**：风控块 C5「账面不可信」红了很久，r2231 已把伤口量出来（同一根 bar 被印两次、5 本重述、-51,395.05 CNY），但那一面自己写着盲区：**「账本自带没有成交流水，所以只报口袋，从不报原因」**。本面回答「原因」。

**答案**：原因是**环境变量**。`live.paper` 这一行决定仓位规则：

```python
mode = os.environ.get("BIGMONEY_REGIME_GUARD", "shadow")
```

`enforce` 会把 YELLOW 执行日（本窗 30 天）的开仓**减半**；`paper_run` 每次都从建仓日全窗重放，所以一次忘记设变量的运行 = 用另一套仓位规则把整段历史重算一遍，已发布的 bar 跟着动。S6 链里那句 `$env:BIGMONEY_REGIME_GUARD='enforce'` 是唯一的记忆，账本身份里没有它。

**面**：`scripts/paper_guard_mode_drift.py` → `results/paper_guard_mode_drift.json` + `research/PAPER-GUARD-MODE-DRIFT.md`

## 门（全部实跑，rc 原样）

| 门 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/paper_guard_mode_drift.py --selftest` | **18/18 PASS**（rc0） |
| 实跑 | `python scripts/paper_guard_mode_drift.py` | rc0 · `MODE_IS_THE_RESTATEMENT` · 5/6 重述、5 由模式解释、改写 -34,238.82 CNY |
| 幂等对账 | `python scripts/paper_guard_mode_drift.py --check` | **CHECK OK**（rc0） |
| 负控（篡改） | 手改 `traders[0].enforce_equity` +1.00 → `--check` | **rc4 点名 `COMPOSITE-CE-01 enforce_equity: 982831.470000 vs 982830.470000`**，还原 → rc0 |
| 陈旧门 | 任一 `results/paper/*_paper.json` 比本面新 | 打印 `STALE FACE_BEHIND_LEDGER` 并 rc3（文案含 STALE＝链腿会付费补写，r1850 契约） |

## 结论（钱面）

| 交易员 | 已提交（HEAD，enforce 印刷） | 盘上（shadow 重印） | 重述 |
|---|---|---|---|
| COMPOSITE-CE-01 | 982,830.47 | 979,634.08 | -3,196.39 |
| COMPOSITE-CE-02 | 977,953.38 | 966,466.47 | -11,486.91 |
| DROUGHT-CE-01 | 994,450.43 | 988,900.87 | -5,549.56 |
| ENGULF-CE-01 | 988,834.31 | 977,668.61 | -11,165.70 |
| VOLATILITY-CE-01 | 990,675.40 | 987,835.14 | -2,840.26 |
| NEEDLE-DE-01 | 1,000,000.00 | 1,000,000.00 | —（无持仓，模式不可见） |

- **5/6 本重述，全部由模式解释，合计 -34,238.82 CNY**（＝ r2231 量到的 5 个读者缺口之和，逐分相等）。
- **成交侧指纹**：两种模式之间 20 处成交不同，**20 处都是「同一开盘价、手数恰好一半」，价格被改动 0 处** → 不可能是行情面板修订，只能是 `_enforce_mask` 的 YELLOW 减半（`entry_size_scale`）。
- **两个历史都由今天的面板逐分复现**（shadow==盘上、enforce==HEAD，6 本全中）→ 反证价格面板在两次印刷之间没动过。

## 自检覆盖的判据（18 腿，含六条负控/方向腿）

- 模式识别：`mode` 键 → 值；旧版块（`v3_state_tail`/`enforced`）→ enforce；空块/None → `unknown`（L1-L3，不许把「读不出」读成 shadow）
- 容差：1 分为尺（L4）；**空白不是零**（L5，缺面永不合）
- 归因方向：shadow=盘上 + enforce=已提交 → ATTRIBUTED（L6）；**方向反了 → NOT_MODE**（L7，这是本面的缺陷，不是归因）
- 无持仓书 → MODE_INVISIBLE，绝不计入「相符」（L8）；无账本 → UNMEASURED，不是 clean（L9）
- 汇总三支：全归因 / 部分 / 无重述（L10-L12）
- 月度改写按印刷的 return 判、不按 bar 数（L13-L14）
- 成交流差按 (date,symbol) 配对，改价能被看见（L15-L16）
- 减半指纹本身：同价半量 → 命中；同量改价/缺边 → 不命中（L17-L18）

## 自捕获（发生在本轮内，如实留档）

1. **首跑自检 2 条命中的是真 bug**：`overall()` 只读 `t["verdict"]`，缺键时会把整面判成 `RESTATEMENT_NOT_EXPLAINED_BY_MODE`——生产路径刚好总会写这个键，所以这个缺陷只在**没有中间判词的记录**（自检/下游复用）上暴露。修法＝`overall()` 内部回落到 `classify(t)`。这正是「自检腿先于面出生」的价值。
2. **进路上的假设被证据推翻**：本轮先用 `git log -- data/daily` 找到 11-27 21:12 的 `8d7340d8f5`（round 2185）确实在两次印刷之间改过 100+ 个 `data/daily/*.csv`，差点把「数据修订」写成原因。两条反证否掉它：①裸码面板（`load_core` 只读纯 6 位文件名）在 11-27 15:35 之后**一个都没被改**（prefixed `sh*/sz*` 文件是另一条线，引擎不读）；②同一份今天的面板能**同时**复现两个历史印刷——面板若改过，不可能两边都对上。教训：`git log --name-only` 只证明「文件被提交过」，不证明「引擎读的那个文件变了」。

## 本机上下文（诚实记录）

- 竞争探针 **rc3 CONTENTION**（同机 interactive 宿主 pid=52748，age 307min；peer 轮前写过 19 个共享面，重叠窗 0）→ 按 r1907/r1927：**本轮只做新增文件面**。未改 `Tools/s6_chain_bmc.py`（peer 有未提交改动）、`smoke_test.py`、`live/paper.py`、任何既有 `results/` 面、`docs/live_usage/*`、`knowledge/METHODOLOGY_ASSETS.md`；**未跑 S6 链、全量冒烟、watermark/compute_audit/dualrun**（均写共享面）。
- 孤儿面 **0**（`Tools/orphan_face_probe.py`：py_faces 5 / orphans 0 / resident_servers 2）。
- 集团 `decisions.md` 水位本窗未重读（CONTENTION 零触碰，沿用 250,586B sha `79e3083b85c1`，承 r2232/r2237/r2241 同法）。
- 工作树 100+ 项脏＝peer 未提交改动，本窗零触碰；本轮定向 add 五件。

## 未做的（不要读成做过）

- **未改 `live/paper.py`**（修法在第 3 节，但它和账本都是共享面，需 CONTENTION 解除或由 peer 窗落地）。
- **未重建账本、未刷读者面**：C5 红块的清除命令（`strategy_scorecard.py`+`paper_equity_recheck.py`）在 bm-c 是 host-guard 诚实 no-op（执笔人=bm-a），本机跑也清不了。
- **未判「enforce 该不该是默认」**：这是政策面（REGIME_GUARD s3 / T-21 拥有），本面只证明「模式换了、历史就换了」。
- **未覆盖 10-27 那 4 次重述**：本面只对比「HEAD 印刷 vs 盘上印刷」这一对；10-27 的 9 次事件里另外 4 次需要逐个取历史印刷点（r2231 已量形状，原因同族但未逐条配对）。
- 未测：若模式被写进 `firm/traders/*.json`，历史会以哪个为准（这需要一次账本重建，属共享面动作）。
