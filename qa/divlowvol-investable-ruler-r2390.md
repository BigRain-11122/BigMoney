# QA · 红利低波前向实绩第三把尺子（可买对）+ 面板半成品守卫

r2390 bm-c · 2026-12-02 · 脚本 `scripts/divlowvol_live_track.py`

## 本轮交付

1. `etf_pair_bench()`：把 512890+510880 等权对作为**第四条读数**加进前向实绩面
   （此前只有全市场/低波半区两把买不到的尺子）。
2. `provisional_window` + `panel_bar_coverage`：按 bar 覆盖率判定「面板还在长」，
   页面改印「面板还没有这一天的 bar」，不再把未采集印成「买不到」。
3. `check` 的两条移动面（覆盖率、对）单独点名，不判红（r1861「面在动 ≠ 面算错」）。

## 验证证据（命令与结果）

| 项 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts\divlowvol_live_track.py selftest` | **36/36 PASS**（新增 8 腿：拆分调整/对到 cutoff 定价/半对不可测/页面印上界/等待页不印数/覆盖率计数/半成品标记/表格文案切换） |
| 面生成 | `run` | rc0，`entry_bar=2026-12-02`，`provisional_window=true`，`n_measured=1/20` |
| 对账 | `check` | rc0 `CHECK_OK`（首跑曾 rc3 `CHECK_DRIFT panel_bar_coverage 302->303`＝采集器正在写它数的那根 bar，改列为移动面后转绿） |
| 负控① | 拆分不调整 | 自检腿以 1.639→0.801 的真实事件构造，若不错位则读数 −51%，腿必红 |
| 负控② | 半对冒充整对 | 空目录夹具 → `ret_pct=None` + `why` 非空 |
| 负控③ | 面板半成品 | 只有 1/4 符号有末根 bar 的夹具 → `provisional_window=true`、页面印「面板还在长」、不出现「买不到」 |
| 台账闸 | `python scripts\attrition_ledger_guard.py scan` | CLEAN |

## 未做（如实）

- 全量冒烟（约 950s）与全量 S6 链（446 腿）：本轮 `repo_write_contention` rc=3 CONTENTION
  （同树另一交互宿主在写 `docs/live_book`／`docs/live_usage`／`research/ARBITER-BOARD.md`），
  按 r1907 只落**新增/车道自有文件**，未跑链、未跑全量冒烟；接链腿留下轮。
- CEO 页（`scripts/ceo_live_usage.py`）未接第三把尺子的行：该文件正被另一宿主使用，
  按同树多宿主律本轮不动；`render_md` 已把它印在车道页上（`docs/divlowvol_live/`）。
- 12-02 新 bar 的个股面板只填了 318/5,213 只，故 12-01 那一代的 3 日读数**不作判决**，
  只作「对在跟着同一窗口走」的演示；提出结论用的是**已结算的 2 日窗**。

## 结论给读者的一句话

在**买得到**的对手面前，这个 20 只月度换手名单这一窗输 0.81pp（毛）/ 0.90pp（扣成本）；
在同族风格（低波半区）和全市场面前它是赢的。三把尺子必须一起印，否则「赢了」会读成两遍。
