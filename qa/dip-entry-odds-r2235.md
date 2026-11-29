# QA 证据包 — r2235 · etf_book_dip_entry_odds

**问题**：r2233 印了这本书的无条件赔率（1428 个一年起点里 93 个亏钱），但今天要下场的人不是一个随机起点——这本书正处在自己最高点下方 **-5.36%**。已发布面没有一张回答「在水下入场，是不是坏起点」。

**面**：`scripts/etf_book_dip_entry_odds.py` → `results/etf_book_dip_entry_odds.json` + `research/ETF_BOOK_DIP_ENTRY_ODDS.md`

## 门（全部实跑，原始 rc 见下）

| 门 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_dip_entry_odds.py --selftest` | **24/24 PASS**（rc0） |
| 实跑 | `python scripts/etf_book_dip_entry_odds.py` | rc0 · 56.8s · cutoff 2026-11-27 · bars 1672 |
| 逐字对账 | `python scripts/etf_book_dip_entry_odds.py --check` | **CHECK OK** json+md 双向逐字节（rc0） |
| 负控（篡改） | 手改页面 `-5.36%` → `-6.36%` 后 `--check` | **rc4 CHECK FAILED @char163**，随后重生成 → rc0 |
| 与已发布面对账 | 重建序列 12 个月亏钱起点 vs `results/etf_book_losing_odds.json` | **93 / 1428 == 93 / 1428 → REPRODUCED** |

## 自检覆盖的判据（24 腿，含四条负控）

- 分档边界：`NEAR_HIGH` 含 -2.00%、`DEEP` 含 -8.00%（左闭右开方向钉死）
- 回撤路径：单调上涨→全 0；单次下探→深度精确等于该跌幅；回升后深度按新峰重算
- Spearman：完全单调 +1 / 反向 −1 / 常数 0 / **全等值不得造出相关性**（重复值用平均秩）
- **正控**：构造「深度真预测收益」→ 必须被判显著
- **负控**：构造「独立标签」→ 不得被判显著
- **成块置换 null 更宽**（r2232 同族）：标签平滑时 0.656 vs i.i.d. 0.049；标签为白噪声时 0.037 vs 0.050 **不会**总是更宽（守卫不是恒开）
- 空档位：`measured=False` 且**不带 `count_losing` 键**（未测 ≠ 零，r98 族）
- 分档等于起点的完整划分（不丢不重）
- `today_state` 读最后一根 bar（不读墙钟）；新高日必落 `NEAR_HIGH`
- 短序列 → `n_starts=0`（不抛、不报零）

## 本机上下文（诚实记录）

- 竞争探针 **rc3 CONTENTION**（同机 interactive 宿主 pid=52748 在跑，轮前 41 个共享面被写，重叠窗 0 写）
  → 按 r1907：**本轮只做新增文件面**，未改 `docs/live_usage/*`、`dashboard_status`、`Tools/s6_chain_bmc.py`、`knowledge/METHODOLOGY_ASSETS.md`，**未重跑 S6 链、未跑全量冒烟、未跑 watermark/compute_audit/dualrun**（均写共享面）。
- 孤儿面 0（`Tools/orphan_face_probe.py`：py_faces 5 / orphans 0 / resident 1）。
- 集团 `decisions.md` 水位本窗未重读（CONTENTION 零触碰，沿用 250,586B sha 79e3083b85c1）。

## 未做的（不要读成做过）

- 未接 S6 链尾、未加冒烟腿（`Tools/s6_chain_bmc.py` 与 `smoke_test.py` 都是共享面，需 CONTENTION 解除）。
- 未做现金计息臂（本面口径=引擎现金 0%；r2234 已证现金生息把 93 降到 76，属整体上移，不改变本面的相对比较）。
- 判词的「不可分」不是「没效应」：6 个非重叠一年窗不足以分辨，这是本面的诚实上限，不是结论的强度。
