# 冒烟 8 红归因面 · r2812 bm-c（2026-12-12 13:1x 窗）

> 正身：`results/_smoke_red_triage.bm-c.json`（工具 `Tools/smoke_red_triage.py`，selftest 9/9）
> + `results/etf_equity_alpha_face_stamp_probe.json`（新探针 `scripts/etf_equity_alpha_face_stamp_probe.py`，selftest 3/3）
> 冒烟源：`results/_smoke_r2810.out.txt`（958 腿，947 PASS / 8 FAIL / 3 UNVERIFIED，wall 1948.4s）

## 本轮环境判读（先于归因）

`Tools/repo_write_contention.py` 判 **rc=3 CONTENTION**：另有 3 个宿主存活，本窗开始前 45 分钟内 154 个共享面被写。
实证仍在动：`results/etf_equity_alpha.json` 于 **13:17:16**（本窗开始后 7 分钟）被对端重建。
→ 按 r1907 同树多宿主律，本窗**只做新增文件面**，禁改共享面、禁重跑 S6 链。8 红全部落在共享面，故本轮不修，只定谳。

## 8 红逐条定谳

| # | 腿 | 类别 | 当前态 | 定谳 |
|---|---|---|---|---|
| 1 | `product: chain contract-word audit (live column still matches its scripts)` | STALE_MOVED | STILL_RED | 链腿表（`s6_chain_bmc.py` LEGS）被对端改动，本面未重推 → 真 STALE，修法=重推发布面 |
| 2 | `product: one decision clock (every printed answer still re-derives)` | PARITY | STILL_RED | `etf_book_next_decision.py check` 投影 needed_sessions 19≠18 → 真红，待诊断 |
| 3 | `product: the ticket behind the page states the same two days (link walk)` | OTHER | **已自愈** | `etf_book_ceo_page.py selftest` 现 494/494（冒烟时 493/494）=对端中间态 |
| 4 | `config: no premium is priced in CNY against another session's NAV` | OTHER | 待查 | 11 腿 FOREIGN_NAV_UNDISCLOSED（`etf_premium_universe_probe_all.json`） |
| 5 | `product: the CEO page prices the carry book's zero (funding line)` | OTHER | 待查 | 页面自盖章缺失（r1781） |
| 6 | `product: the CEO page prices the book's idle cash (r1908)` | OTHER | 待查 | 同上，`LIVE-latest.md` 无 `generated` 戳 |
| 7 | `product: the page names which half refused the carry product (r1910)` | OTHER | 待查 | 同上 |
| 8 | `product: the capital yield face prices what a yuan earns at every wallet size` | OTHER | **STILL_RED** | 见下节定谳 |

## 第 8 条：r1934 族第三实弹（cutoff 漂移被印成 CHECK FAILED）

实测：`etf_book_capital_yield.py check` 返回
`CHECK FAILED: INPUT_DRIFT {"field": "equity_yield", "published": 0.1234, "recomputed": 0.1233}`。

根因两面（`scripts/etf_equity_alpha_face_stamp_probe.py` 定谳）：

1. **`results/etf_equity_alpha.json` 发布面不印 cutoff**：顶层键 = `cell/execution/universe_class_counts/runs/attribution/mixes_note/book_shape/yearly_all/yearly_gross_by_class/caliber`，
   无 `evidence_cutoff` / `generated` / `asof` / `cutoff` 任一字段。→ 下游无从判断「面是否推进」。
2. **`etf_book_capital_yield.py` 的 `cross_check()` 顺序错**：先比 `ceiling → k_now → equity_yield → cash_yield` 的数值漂移（超 `DRIFT_ABS_RATE=1e-12` 即 `INPUT_DRIFT`），
   **最后**才比 `cap.evidence_cutoff != out.evidence_cutoff`（`CUTOFF_DIFFERS`）。面板推进一根 bar 时，数值必然动，于是永远先撞 `INPUT_DRIFT`。

判词：**这不是算术回归，是面在动**。按 r1934「自己的 cutoff 动了就喊 STALE」+ r2605「发布面自身无 cutoff 字段只喊 STALE_PANEL，不判 CHECK FAILED」，
正确读法应是 `STALE_PANEL` / `CUTOFF_DIFFERS`，而非红。

## 下一轮修复单（按序，均属共享面，须等 CONTENTION 解除）

1. `scripts/etf_equity_alpha.py`：写面时补 `evidence_cutoff` + `generated`（当前 `out` 只有 `cell/execution/...`）。
2. `scripts/etf_book_capital_yield.py::cross_check`：把 cutoff 对判**提到所有数值漂移检查之前**；输入面无 cutoff 字段时返回 `STALE_PANEL` 而非 `INPUT_DRIFT`。
3. `smoke_test.py`：把 `scripts/etf_equity_alpha_face_stamp_probe.py --selftest` 接成回归腿（本轮新增探针已就位，未接线=避免改共享面）。
4. 第 1/2 条修好后，第 8 条腿应转绿；其余 7 条按上表逐条重推或诊断。

## 证据

- `results/_smoke_red_triage.bm-c.json` — 8 红三态判读（STILL_RED=2 / SKIPPED_KIND=1 / UNKNOWN=5）
- `results/etf_equity_alpha_face_stamp_probe.json` — `FACE_HAS_NO_STAMP` + drift `-0.0001`
- 未改动任何共享面（`git status` 只应见本卡 + 探针 + 结果面三件新增）
