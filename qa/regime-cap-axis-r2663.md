# QA · 帽值是哪一天推出来的（r2663）

对象：`scripts/regime_cap_breach_timeline.py`（面 `results/regime_cap_breach_timeline.json` + 页 `research/REGIME-CAP-BREACH-TIMELINE.md`）

## 缺陷（出生站 = 页面，非判决）

r2662 把「时钟 bar 取最新面、落后那一天的热度轴带日期与陈旧旗」修进了时钟页
（`results/market_clock/CALL-2026-12-08.md`）。但**读帽值的下游面一个都没接这句**：

- `regime_cap_breach_timeline` 读 `regime_cap_vs_book.json` 的 `ladder_cap=0.20`，
  不知道这个 20% 是按哪一天、哪几根轴判出来的；
- 页面把 20% 印成既成事实，读者无法分辨「今天的 20%」与「12-08 的政体/板块 + 12-07 的热度拼出的 20%」。

这就是 r1850 族的形状：一条腿静默回退到旧面，页面上一个字都不留，于是永远治不好。

## 修法（判据不动，只加披露与自证）

1. 新增 `load_clock_axis()`：读 `results/market_clock/call_latest.json` 的
   `asof / clock_cell / position_cap_ladder / heat_asof / heat_stale`。
   缺面 = 记 `problem` 并进 `input_problems`，**不当作 0、不中止裁决**。
2. `build()` 输出 `clock_axis` 块与 `axis_verdict` 四态：
   `AXES_ON_ONE_DAY` / `CAP_MINTED_ON_STALE_AXIS` / `CAP_FROM_A_DIFFERENT_LADDER` / `CLOCK_FACE_UNREADABLE`
   （帽面缺或导出缺时 `NOT_JUDGED`）。
   - `cap_matches_clock`：帽面的 `ladder_cap` 与时钟声明的 `position_cap_ladder` 是否同一档（1e-9）；
   - `bar_vs_export`：时钟 bar 对最后一个导出会话 = `same_day` / `older` / `newer`；
   - `stale_axes`：逐轴点名带日期（`heat@2026-12-07`、`clock_bar@...`）。
3. 页面新增一节「帽值是从哪一天的时钟上摘下来的」：时钟 bar / 格 / 声明帽 / 帽面帽 并排，
   混合读日单独一行红字提示；时钟 bar 比导出尾旧时另起一行。
4. `check` 把 `axis_verdict` 与 `clock_axis` 并入比对键：轴一动（时钟前进、热度追上、
   帽档变了）→ STALE，由本面重跑自愈；不再是一条永远不说 STALE 的红。

## 证据（本窗实跑）

- `--selftest` → **34/34 PASS**（新增 8 腿：同日全轴 → `AXES_ON_ONE_DAY`、同日不印混合读日、
  时钟落后 + 热度陈旧 → `CAP_MINTED_ON_STALE_AXIS` 且两轴各自点名、页面出「混合读日」与
  「比最后一个导出会话」、帽档不一致 → `CAP_FROM_A_DIFFERENT_LADDER`、
  缺时钟面 → `CLOCK_FACE_UNREADABLE` 且不阻断裁决）。
- `run` → verdict 不变 `CAP_MET_ONCE_THEN_RELEVERAGED`；binding 24 / latest 2026-12-08 /
  above 3 / total_excess 1,311,053 / episodes 4 / reversals 3 / friction 3,674。
- `check` → **rc0 ok**。
- 活读数：`axis_verdict = CAP_MINTED_ON_STALE_AXIS`，
  `clock_axis = {bar 2026-12-08, cell RED_COOL, declared_cap 0.2, heat_asof 2026-12-07,
  heat_stale true, bar_vs_export same_day, cap_matches_clock true, stale_axes ["heat@2026-12-07"]}`。

## 诚实边界

1. 只把披露接到了 timeline 这张读者面；`regime_cap_vs_book.py`（帽面本身）只读了
   `CLOCK_PTR` 的 `cap`，尚未带 `heat_stale` —— 列下轮。
2. 帽档一致只证明「帽面与时钟声明同档」，不证明「这档在 12-07 的热度下也对」——判据面不归本面。
3. 时钟 bar 落后导出尾这一态本窗未触发（两处同为 12-08），只有合成腿验证过。
4. S6 全链本轮未整链重驱（只直接重算了本面 + 两条守护腿），513 腿如实未跑。
