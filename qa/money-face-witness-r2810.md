# QA · 同名钱字段跨面对账（r2810 bm-c）

对象：`scripts/etf_book_money_face_witness.py` / `results/etf_book_money_face_witness.json` / `research/ETF_BOOK_MONEY_FACE_WITNESS.md`

## 验收

| 项 | 证据 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_money_face_witness.py selftest` | **16/16 PASS** |
| 正式跑 | `run` | rc0，`verdict=SAME_BAR_MONEY_FIELDS_AGREE`，扫 395 面 / 坏件 0 / 组 12 / 见证 4 / 单面 5 |
| 自洽门 | `check` | rc0 `CHECK OK verdict=SAME_BAR_MONEY_FIELDS_AGREE rows=9 divergences=0` |
| 未知子命令 | `bogus` | rc2、先于任何写盘（r2782 族） |
| 幂等 | 同窗两次 `run` | 输出字段逐字相同（唯一随时间变的是扫描面数，本轮 394→395 来自另一宿主新落一张面） |
| 零网络 | 全脚本 | json/glob/os/sys，零请求 |

## 本窗自捕（两条，都已焊进自检）

1. **见证自己瞎了**：首版拿整份 `book` dict 当身份，而两张面描述同一本书时 `book` 里各写各的元数据（`k_now` 有无不同）→ 同一本书被拆成两个组，12-09 上本来能对上的上限只报成 SOLE。**自救信号=首跑输出全是 SOLE**（一个什么都见证不了的见证器）。正法=`book.name` / `book.n_hold` 认书，L13 钉死。
2. **同一把估算器被 rules 文字拆开**：`caliber` dict 里既有 `rules` 说明、也有只有一张面用的 `lot_shares`；逐字比 → 上限再次只报 SOLE。正法=口径只认 `tail_sessions/pct/entry_lag`，L16 钉死。

两条都是「输出看起来绿灯、其实什么都没比」的类型（r1850 家族）：**一个见证器必须证明它看见过东西**——所以本面把 `witnessed`（真比过的字段数）与 `sole`（只有一张面）分开印，判词三态里 `ONLY_ONE_FACE_PER_BAR` 不是绿灯。

## 未验（如实）

- 没在「两张面真打架」的现实样本上实弹过（本窗 0 分歧）；分歧路径只有自检 L2/L7/L8/L10 的合成样本。
- 没登记链腿/冒烟腿（本轮 CONTENTION，add-only）。
- 未纳入 `docs/live_usage` 与 `cb_*` 族读者面。
