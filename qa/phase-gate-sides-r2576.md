# QA · 阶段门第三个词花错了地方（r2576 · bm-c）

**被审面**：`scripts/etf_book_phase_gate_sides.py`（新增咨询面）
**产物**：`results/etf_book_phase_gate_sides.json`
**卡**：`research/ETF-BOOK-PHASE-GATE-SIDES.md`
**上游收据**：`results/etf_book_phase_gate.json`（asof 2026-12-04T17:40:22+08:00，last_bar 2026-12-04）

## 一、完成判据（逐条实测，非自述）

| 判据 | 命令 | 实测 | 结论 |
|---|---|---|---|
| 自检全绿 | `python scripts/etf_book_phase_gate_sides.py selftest` | **15/15 legs passed** | PASS |
| 面可生成 | `... run` | rc0 · `books=3 caliber_rows=12 misreads=3` | PASS |
| 面可复算 | `... check` | rc0 · `check OK: 3 books / 12 caliber rows / 3 misread(s)` | PASS |
| 免 import 生产者 | L9 腿 | `candidate_year_gate_phases` 不在 `sys.modules` | PASS |
| 不改上游 | 本面不写 `results/etf_book_phase_gate.json` | 只读 | PASS |

## 二、自检腿覆盖了什么（15 腿）

- **L1** 本卡动机正例：`nobond_vt08_adopted` 净 top-2 五相位 5/5 越线、spread 11.37 > margin 9.14 → **REFUSE**
- **L2** 反例（放宽不是通票）：1 过 4 挂 → 第三个词保留
- **L3** 一致通过 + 宽 spread → ADMIT
- **L4** `ge` 方向：`nobond_base` 有效年数 5/5 过线、spread 175.35 > margin 174.75 → **ADMIT**
- **L5** `ge` 方向全体挂 → REFUSE
- **L6** 未知 `pass_when` 抛错，不默认
- **L7** 单相位 spread=0，按自身 side 判
- **L8** 读在线上算过（`le`），不是 mixed
- **L9** 本面不 import 生产者（防「陈旧收据让两面同构」）
- **L10** `book_sides` 四口径全重派生，只标出误读那一条
- **L11** 发布值与相位行不符 → `best_matches=False` 被抓
- **L12** 未发布口径 → 印 `CALIBER_NOT_PUBLISHED`，不猜
- **L13** 少数派是**更小**那一侧，按相位起点命名（`nobond_base` → `2020-01-08`）
- **L14** `check` 只读——跑完 `check` 后产物字节恒等（**本轮实弹的同族**：`supply_candidate_face.py` 裸 `check` 写面致其消费者 STALE）
- **L15** `build_payload` 确定性且不写盘（两次调用字节恒等，产物 mtime 不变）

## 三、三条误读（产物读数，逐字）

| 书 | 口径 | 区间 | 线 | spread | margin | 印出来 | 应为 |
|---|---|---|---|---|---|---|---|
| nobond_vt08_adopted | net_top2_share | 0.706647 → 0.820325 | 0.70 | 11.3678pp | 9.1354pp | UNADJUDICABLE_CALIBER | **REFUSE** |
| nobond_base | effective_years | 4.026723 → 5.780246 | 3.0 | 175.3523pp | 174.7491pp | UNADJUDICABLE_CALIBER | **ADMIT** |
| nobond_vt08_floor_050 | gross_top2_share | 0.491998 → 0.662437 | 0.70 | 17.0439pp | 5.5151pp | UNADJUDICABLE_CALIBER | **ADMIT** |

书级：`nobond_vt08_adopted` UNADJUDICABLE_PHASE → **REFUSE**（5/5 挂，线不在区间内）。

## 四、未验证（如实）

1. **没有改** `candidate_year_gate_phases.py` 的 RULE（冻结于读之前）；本面是 ADVISORY ONLY。
2. **没有改** `results/supply_candidates.json` / 供给日历面 / 任何下游判词。
3. **没有接** 冒烟腿 / 链腿（`Tools/s6_chain_bmc.py` 是 peer 在写的共享面；竞争窗律不动）。
4. 相位集固定 5 个周度起跑（2020-01-01..2020-01-29），**未**扫更大相位网格——
   按 r2520「加密网格不加样本」，那是错方向。
5. 只吃一张收据（`etf_book_phase_gate.json`）；收据本身若重跑，本面 `--check` 会报 STALE。

## 五、竞争窗声明（r1907）

轮首 `repo_write_contention` = **CONTENTION rc=3**（两宿主活：pid 8656 interactive / 28760 本窗；
peer-only 写 20 张共享面，含 `research/MONEYFLOW-ENDPOINT-FLAKE.md`、`results/etf_book_k_gap.*`、
`results/chain_contract_word_audit.json` 等）。
**本轮只落新增文件面**：新脚本 1 件 + 新产物 1 件 + 新研究卡 1 件 + 本 QA 卡 1 件 + 轮报告/state/心跳；
**未改**任何 peer 写过的共享面，**未重跑** S6 链。证据指针 `results/_repo_write_contention.bm-c.json`。
