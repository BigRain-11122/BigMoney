# pool-origin 面回执（bm-c 竞争态旁路轮·未占轮号）

- 时间：2026-11-29 15:2x（本机 bm-c，第二宿主）
- 轮首探针：`Tools/repo_write_contention.py --lookback-min 45` → **rc3 CONTENTION**
  - 证据：`results/_repo_write_contention.bm-c.json`
  - 另一宿主 pid=52748（codely 交互会话，2026-11-28 22:58 起，CIM 确认存活），14:51:40 仍在写 ARBITER-BOARD.md / results/arbiter/STATE.json
  - 处置：按 r1907/r1927 同树多宿主律，本轮**只落新增文件面**；禁改共享面（未写 `fleet/machines/bm-c.json`、未写 `round_reports-bm-c.md`、未跑 S6 链）
- 孤儿面：`Tools/orphan_face_probe.py` → py_faces=4, orphans=0

## 本轮产物（全部新文件）

| 件 | 路径 |
|---|---|
| 面脚本 | `scripts/etf_book_pool_origin.py` |
| 机读面 | `results/etf_book_pool_origin.json` |
| 读者面 | `research/ETF-BOOK-POOL-ORIGIN.md` |
| 回执 | `qa/pool-origin-r2273.md` |

## 判词与读数

- `POOL_WIDENED_5.7x` / `LOCK2020_CAGR_MINUS_0.73pp` / `WIDTH262_CAGR_MINUS_0.04pp`
- 票池：2020-01-02 有 tape 225 只 → 2020 年中在交易 277 只 → 2026 年中 1576 只（宇宙 1648）
- A 全池 +7.12% / SR 0.748 / MDD -13.14%（谷底 2020-03-17）
- B 锁池 225 +6.39% / SR 0.647 / MDD -13.14%
- C 宽度 262（10 次中位）+7.08% / SR 0.729 / MDD -13.14%
- 未来泄漏检查：253 决策日、1169 次选中、**future_picks=0**

## 读数含义（对这本书有利的负结果）

1. 禁掉此后上市的 1423 只，年化只少 0.73pp → 这本书不靠"后来才有得买"的品种。
2. 池宽从 277 长到 1576 几乎不发钱（C≈A，差 0.04pp）→ 发钱的是排名规则不是池宽。
3. 最疼的时刻（2020-03）恰好是最窄的时刻（277 只），池子长起来后回撤没再刷新。

## 拒绝宣称（已在面内第四节逐条印出）

- 幸存者偏差**无法**从面板内部修正：1648 条里只有 6 条先停，本身就是"清盘 ETF 从未写下"的证据；不出数字。
- 本面 A 臂走 `run_next_open`，与已发布书（`etf_robust_pf.open_to_open_equity`，裸格 9.13%）不同引擎；只 A/B/C 相对差同尺，**不得**把本面 A 当作书的公布收益。

## 验证证据（可复跑）

```
python scripts/etf_book_pool_origin.py --selftest   # selftest 6/6
python scripts/etf_book_pool_origin.py --write      # 144s, rc0
python scripts/etf_book_pool_origin.py --check      # CHECK_OK (face 2026-11-27, panel frontier 2026-11-27), rc0, 1s
```

负控（r2208）：手改面内 `+7.12%` → `+7.13%`，`--check` 返回 rc3 并点名第 29 行；按字节复原后 rc0。

## 本轮自捕（三轮迭代内修掉）

1. 判词单位/符号错：初版印 `LOCK2020_CAGR_+0.01pp`（未乘 100 且符号反向）；修正为 `MINUS_0.73pp`，并把结论句「只掉 -0.73pp」的双负号改为「只少 0.73pp」。
2. 标签与算术不一致：B 臂初版标「锁池 262」而实际 `listed_before_2020_01_02=225`；改为从数据取数（r2157 族）。
3. `--check` 初版重跑全引擎 142s（违反 r1935「自检锚输入不重算自己」）；改为读盘上 json 重渲染比对 + 单条 510300 尾 bar 新鲜度探针，降到 1s，并按 r1850 让漂移文案自称 `STALE FACE_BEHIND_PANEL`。
4. 表格冗余列「累计曾上市」等于「在交易」（因面板无退市），改为「已停止（退市痕迹）」恒 0 列并加脚注点明这就是结构性缺口。

## 未做（如实）

- 未接 S6 链（竞争态禁跑）；下一轮 CLEAN 时建议加一条探针腿（mtime 比对面，r1907 只比 mtime）。
- 未写心跳 orders_ack / 未追加轮报告（共享面，禁改）。
- 未更新 WORK-BANK / 看板（共享面）。
