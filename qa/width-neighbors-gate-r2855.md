# r2855 · CEO 页唯一在读的宽度面：第一次带上日期，也第一次会说「我旧了」

日期：2026-12-19 · 机 bm-c · 部门：工程 / 研究
上游线索：r2849/r2851/r2852（给 3 张面装输入指纹门）→ r2853（9 张里唯一 DRIFT 的是 `etf_book_width_neighbors`，
`evidence_cutoff` 为 null，读者=CEO 页）→ r2854（另 7 张 NO_BUILD_ENTRY 面经 CLI 重跑后 7/7 DRIFT）→ 本轮。

## 本轮做了什么（r2853 遗留的第 1 步）

`etf_book_width_neighbors`（`scripts/etf_book_width_neighbors.py`）是 CEO 页读的宽度面
（`scripts/etf_book_ceo_page.py::width_neighbors_face` 把它整块印在页上）。
r2853 量出它在今天面板上会改数（10/20/40 日那道「最差一格仍有」从 +0.75pp 缩到 +0.23pp），
但它的 `check()` 只重算自己的算术、没有 cutoff 也没有指纹，所以链永远绿。

本轮按 r2852 的同一把尺（`scripts/face_input_gate.py`）修它：

1. **cutoff 落地**：`build()` 里原先把 cutoff 读自 `cells[*].bar`，而 `etf_robust_pf.stats`
   根本不带 `bar` 字段 → 已发布面 `evidence_cutoff` 恒为 null。改为读面板自己的最后一根 bar
   （`etf_equity_alpha.panel_bar()`，全仓同一把尺）。
2. **pin 尺**：写面时记 `inputs_digest = FIG.pins(INPUTS, script=__file__)`（上游面
   `results/etf_book_width_return.json` + 5 个生产者脚本），改代码或上游面动了即 STALE。
3. **check 第一行过门**：`FIG.stale_reasons(...)` 非空 → 打 `CHECK STALE: ...` 且 rc3
   （r2576 链契约：词 + 非零退出）。
4. **重算发布**：按当前面板（12-11）重跑 `run`，面回到 12-11 并带 pin。

## 实测读数

| | 已发布（11-18） | 重算后（12-11） |
|---|---|---|
| 10 日 5→6 名年化差 | +0.75 pp | **+0.23 pp** |
| 20 日 | +1.50 pp | +1.44 pp |
| 40 日 | +1.95 pp | +1.85 pp |
| 「最差一格」安全边际 | +0.75 pp | **+0.23 pp** |
| 判词 | SIX_NAMES_SURVIVES_EVERY_CLOCK | SIX_NAMES_SURVIVES_EVERY_CLOCK（不变） |

判词活着、数字在漂：结论仍是「第 6 名扛过三个调仓钟」，但页面那句安全边际缩了约 69%。
`reproduction` 20 日那格仍与上游面逐位一致（max_abs_diff 0.0）。

## 验证

* `selftest` **22/22**（新增 5 腿：同 bar 当前 / 落后 bar=STALE / null cutoff=UNREADABLE /
  无 pin=NO_INPUT_FINGERPRINT / 上游面动了=pin 抓到）
* 装门后旧面 `check` → rc3 `CHECK STALE: UNREADABLE face cutoff; NO_INPUT_FINGERPRINT ...`
* `run` rc0（73s）→ `check` → `CHECK_OK SIX_NAMES_SURVIVES_EVERY_CLOCK across clocks 10/20/40` rc0
* 链腿：`python Tools/s6_chain_bmc.py --round 2855 --only=etf_book_width_neighbors`
  → `0 etf_book_width_neighbors 1.5s CHECK_OK ...` rc0
* CEO 页读者块：`etf_book_ceo_page.width_neighbors_face()` → ok / cutoff 2026-12-11 /
  min_delta_pp 0.23 / sentence 已带新边际

## 自捕 / 坑

* `R.stats` 不带 `bar`，所以原来的 `next((c.get("bar") ...), None)` 是一句永远不会命中的表达式——
  「字段不在」被印成了「没有日期」，而不是报错。修法是把尺子换到面板文件本身，不是补字段。

## 未做（如实）

* 另 7 张 r2854 量出的 DRIFT 面（seat_mde / class_weight_by_width / commodity_floor_attribution /
  resid_repair / width_vol_tradeoff / capacity_ruler_matrix / capacity_production_fills）
  **本轮没有重算**：只修了 CEO 页读者那一张。它们仍需：(a) 补 cutoff+pin+stale 门；(b) 重算发布。
* 没有跑 S6 全链（只跑了本腿定向链腿）。
* `etf_book_ceo_page.py run` 属 bm-a 宿主守卫，本轮在本机不会重写页面；CEO 页会在链的
  `etf_book_ceo_page` 腿下次跑（宿主侧)时读到新数。
