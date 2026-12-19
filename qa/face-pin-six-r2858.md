# r2858 · 六张下游面装上同款输入指纹门（bar + pin 双尺）＋ top5 冒烟腿

日期：2026-12-19 · 机 bm-c · 部门：工程 / 研究
上游线索：r2857「其余六张下游面补 pin + top5 冒烟腿（≤48h）」

## 本轮做了什么

r2857 给四张「静默绿」的下游面装上了共享 `scripts/face_input_gate.py` 的 bar + pin 双尺，
其余六张面当时只有各自的陈旧检测（cutoff 比对 / 输入 sha256），没有共用这把双尺，
也没有 `inputs_digest` 指纹。本轮把这六张补齐并给 top5 面加冒烟腿：

| 面 | 声明的 INPUTS（全部 pin 的 sha16 + 自己脚本） | selftest 腿 |
|---|---|---|
| `etf_book_target_price` | `results/etf_book_seat_mde.json` | 16→**21**/21 |
| `etf_book_deploy_price` | `results/etf_book_seat_mde.json`、`results/etf_book_target_price.json` | 13→**18**/18 |
| `etf_book_closed_axes` | seat_mde / corr_select / tilt_neutral / era_roster 四面 | 19→**24**/24 |
| `etf_book_admission_gap` | supply_candidates / elected_ruler_phases / admission_ruler_election / capacity_frontier_wide / width_vol_tradeoff 五面 | 31→**36**/36 |
| `etf_book_brake_sensitivity` | width_vol_tradeoff / capacity_frontier_wide / admission_gap 三面 | 22→**27**/27 |
| `etf_book_capacity_slot_vs_sum` | `results/etf_book_year_gate/YEAR-GATE.json`、`results/etf_book_capacity_production_fills.json` | 8→**13**/13 |

每张面做的三件事：
1. `import face_input_gate as FIG`，声明 `INPUTS`（该面写进输出时实际读取的上游面/脚本）；
2. 写面时记 `inputs_digest = FIG.pins(INPUTS, script=__file__)`；
3. `check()` 第一行 `FIG.stale_reasons(face, INPUTS, script=__file__)`，非空即
   `CHECK STALE: ...` 并 `return 3`（保留各自原有检测，不替换）。

并给 `etf_book_top5_pricing` 在 `smoke_test.py` 的 product 元组表里补上两条冒烟腿
（`--selftest` 与 `check`）——r2857 只把它接进了 S6 链，冒烟里没有它。

## 验证

* **装门后旧面负控**（六张旧面还没有 `inputs_digest`）：六张 `check` 实测全部
  `CHECK STALE: NO_INPUT_FINGERPRINT ...` **rc3**（不是 rc0）。
* **重跑六张写手**后：六张 `check` 全 rc0：
  * target_price: `5 target row(s) re-derived, 0 mismatch`
  * deploy_price: `3 scenario(s) re-derived, 0 mismatch`
  * closed_axes: `verdict=NO_AXIS_REACHES_THE_FLOOR axes=4/4`
  * admission_gap: `verdict=NONE_PASSES_THE_FIRST_DOOR candidates=4`
  * brake_sensitivity: `verdict=IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT arms=6 iron_fires=0`（写手重跑 67s）
  * capacity_slot_vs_sum: `C1_FAILS_ON_BOTH_RULERS | sum 5704149 vs slot 5704018`
* **S6 链定向六腿**：`--round 2858 --only=target_price_write,deploy_price_write,etf_book_closed_axes,etf_book_admission_gap,etf_book_brake_sensitivity,etf_book_capacity_slot_vs_sum`
  → 六腿全 rc0（brake 66.3s，其余各 1.0s）。
* **top5 冒烟腿实测**：`python scripts/etf_book_top5_pricing.py --selftest` → `{"selftest": "PASS", "legs": 17}` rc0；
  `python scripts/etf_book_top5_pricing.py check` → `CHECK OK: verdict=BETTER_THAN_NAME_COUNT cutoff=2026-12-11` rc0。
* `py_compile` 全过；`attrition_ledger_guard scan` CLEAN（4 账本）；`idle_trigger.py --worked` idle_rounds→0。

## 面数没动，只多了指纹

六张面的输出里唯一的判别性新增是 `inputs_digest` 字典（+ 原有 `generated`/`ts` 时间戳刷新）；
重算后的读数与 r2857 落盘的 12-11 数值逐项一致（六面 diff 仅 `inputs_digest` 与时间戳）。
唯一的例外是 `research/ETF_BOOK_ADMISSION_GAP.md`：r2857 重跑 JSON 时这条 `run()` 同步重写的
文档在工作树里没随 r2857 一起提交（HEAD 还是 12-04 旧字），本轮随六面一起上链。

## 未做（如实）

* 全量 S6 链（580+ 腿）未跑，只跑了触及的六条定向腿；冒烟未重跑（沿用 12-13 14:09:13 的
  965/965；新加的两条 top5 腿已单独实测通过，下一次全量冒烟才会进入 967 腿计数）。
* `target_price` / `deploy_price` 句子里模板写死的「13.6 年」等措辞未改。
