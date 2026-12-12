# QA — 交付分诊·日期页面规则（r2805）

**面** `Tools/delivery_census_triage.py`（`classify` 新增 `_is_dated_page`）· **底册** `results/delivery_census.json`（head `283305ef81`）· **判词** `ACTIONABLE_FACES_PRESENT`（57 件 / 0.3 MB，`CANON_CANDIDATE`=0）

| # | 检查 | 证据 | 状态 |
|---|---|---|---|
| 1 | 自检 36 腿全过（原 32 + 新 4） | `selftest` → 36/36 | PASS |
| 2 | 两件正典真上了链 | commit `283305ef81` push `1afd16217f..283305ef81`，`git ls-tree origin/main` 含 `docs/live_usage/LIVE-2026-12-12.md` | PASS |
| 3 | 交付后面读数翻面 | 普查 `800→760` 件、`91.09→85.1 MB`；分诊 `CANON 38→0`、actionable `95→57` | PASS |
| 4 | 页面重生成后不再长回待决 | `ceo_live_usage` 腿重跑（页面时间戳 1 行变化）→ 重跑普查 765 件 → 两对孪生落 `REGENERABLE_DERIVED`，`CANON_CANDIDATE` 仍 0 | PASS |
| 5 | 日期形态照真行写 | `docs/live_usage/LIVE-2026-12-12.md`（ISO 横线）与 `docs/live_book/LIVE-BOOK-20261211.json`（8 位数字）各一条腿 | PASS（L16g/L16h） |
| 6 | 近邻不被误救 | `LIVE-2026-12-12-EXTRA.md` → `CANON_CANDIDATE`；`research/LIVE-2026-12-12.md` → `CANON_CANDIDATE` | PASS（L16i/L16j） |
| 7 | 铁律优先级未动 | `Money02/` 仍先于一切；桶序未改 | PASS |
| 8 | `check` 从 rows 重算 | `check` rc0 `actionable=57 basis_head=283305ef81e1` | PASS |
| 9 | 子命令白名单 | 未知词 rc2，两次 `main()` 之间目标文件字节不变（r2782 家族） | PASS |
| 10 | 页面腿可复现 | `--only=ceo_live_usage` rc0，1.5s，md 差异仅「自动生成 <墙钟>」1 行 | PASS |

**未做**：全链 569 腿未跑（只跑 3 条 `--only`）；939 腿冒烟未重跑（面为 10:40 的 STALE_STAMP，被打断的腿不算证据）。
