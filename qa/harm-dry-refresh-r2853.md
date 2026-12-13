# r2853 · 九张「被活代码读着、却永不说自己旧」的面：三张能问，六张问不了——而唯一问得了的那张，今天会改数

日期：2026-12-13 · 机器：bm-c · 部门：工程 / 研究
上游线索：r2848（29 条永不说 STALE 的链腿）→ r2849（9 条被活读 + 2 条无 cutoff 字段）→
r2851（对另一组 5 张面做内存复算：DRIFT 3 / NO_BUILD_ENTRY 1 / 标签 1）→ r2852（给 4 张装上门）→ 本轮。

## 这一轮回答的问题

r2849 只量出「这 9 张面落后 3–7 个交易日、且有活读者」，没有回答最要紧的一句：**落后等于有害吗？**
r2851 在另 5 张面上证明了「有害」可以量（内存重建 → 逐键比对），但没覆盖这 9 张。
本轮用同一把尺子（**import r2851 的 diff/unwrap/cutoff，不抄一遍**）把它们问了一遍。

## 读数（results/harm_face_dry_refresh.json）

| 判语 | 张数 | 含义 |
|---|---|---|
| DRIFT | 1 | 今天重算，已发布面的数会变 |
| NO_BUILD_ENTRY | 7 | 载荷在 `main()` 里内联拼装，**没有内存重建入口**——不写发布面就问不出答案 |
| BUILD_NEEDS_ARGS | 1 | `build()` 存在但要求实参（`ticket_path`/`snap_path`），也不是崩溃 |

**drift 的那一张 = `etf_book_width_neighbors`**，它唯一的读者就是 CEO 页（`scripts/etf_book_ceo_page.py`），
而且面里 `evidence_cutoff` 是 `null`——读者永远没有可比的日期。

已发布（2026-11-18）说法 → 今日面板重算（results/_r2853bmc_wn_fresh.json 留证）：

> 该取证件与取脚本 `results/_r2853bmc_wndelta.py` 命中仓 `.gitignore` 的 `_r[0-9]*` 规则，**只在盘上不入 git**；
> 要复核就重跑一次（约 73 秒，无网络、不写任何发布面）：
> `python -c "import sys;sys.path.insert(0,'scripts');import harm_face_dry_refresh as H,json;print(H.diff_payload(json.load(open('results/etf_book_width_neighbors.json',encoding='utf-8')),H._unwrap(H._load('scripts/etf_book_width_neighbors.py','x').build())))"`


| 调仓钟 | 已发布 5→6 名年化差 | 今日 | 差额 |
|---|---|---|---|
| 10 日 | +0.7500 pp | +0.2300 pp | **-0.52 pp** |
| 20 日 | +1.5000 pp | +1.4400 pp | -0.06 pp |
| 40 日 | +1.9500 pp | +1.8500 pp | -0.10 pp |
| 最差一格 | +0.7500 pp | +0.2300 pp | **-0.52 pp** |

判词 `SIX_NAMES_SURVIVES_EVERY_CLOCK` 不变——**结论活着，数字在漂**。这正是「标签」与「有害」的分界：
读者拿到的方向没错，但页面上「最差一格仍有 +0.75 pp」这句安全边际，今天只剩 +0.23 pp（缩掉约 69%）。

## 为什么七张问不了（这是发现，不是失败）

`seat_mde / class_weight_by_width / commodity_floor_attribution / resid_repair / width_vol_tradeoff /
capacity_ruler_matrix / capacity_production_fills` 的生产者在 `main()` 里内联拼装并落盘。
要问「今天会不会变」只有两条路：写发布面（本轮不许：同宿主竞争 rc3），或先给它们抽一个 `build()`
（改共享脚本面，同样不许）。所以 r2849 的处方「加一个 stale 分支」对这七张**不成立**——
它们缺的不是一个分支，而是一个可复算入口。这是下一步真正该做的活。

## 验证

* `selftest` 13/13（L5「没有 build() 绝不判 DRIFT」/ L6 build 抛错 / L8b 要实参 / L11 结构化 cutoff 不算 cutoff）
* `run` rc1（如实：1 DRIFT + 7 NO_BUILD_ENTRY + 1 BUILD_NEEDS_ARGS，不是全绿才收）
* 未写任何已发布面：唯一输出 = 本工具的 `results/harm_face_dry_refresh.json` + 取证件 `_r2853bmc_wn_fresh.json`
* 复算一致性：`etf_book_width_neighbors` 自己那句「20 日那格与已发布面逐位一致」在两代上都是 0.0e+00，
  说明漂移来自面板前进，不是算术换了

## 下一步（≤48h）

1. 先给 `etf_book_width_neighbors` 补 `evidence_cutoff` 与 stale 分支——它只有 1 个读者、就是 CEO 页，
   面又只有 25 天旧，改动面最小、收益最直接；
2. 再挑 `capacity_production_fills`（已有 `rebuild_fills`）与 `sibling_entry`（`build(ticket_path, snap_path)`）
   两张**已经接近可复算**的面，把入口接进 check，验证「无写入问陈旧」这条路能扩张；
3. 其余五张单列「需要抽 build() 的重构清单」，按读者数排序开工。
