# QA — 时钟 bar 停在旧面 + 逐叶指纹尺子 r2662

## 完成判据

| 项 | 判据 | 实测 | 通过 |
|---|---|---|---|
| 能跑 | `python scripts/market_clock_call.py run` rc=0 | `call written: ...CALL-2026-12-08.md cell=RED_COOL` | ✓ |
| 能跑 | `python scripts/etf_book_ahead_day_weight.py run` rc=0 | `verdict=AHEAD_DAY_HAS_WEIGHT ahead=2 moved=1` | ✓ |
| 能看 | 时钟面印出 bar 与热度轴日期 | CALL-2026-12-08.md 第 6 行带「热度轴陈旧」披露 | ✓ |
| 能用 | 时钟推进一天 → cap 面与 timeline 跟着走 | cap 面 12-07→12-08；timeline `check ok` rc=0 | ✓ |
| 不重判 | 不改任何一条线 | 只有 asof 推导与指纹，无阈值改动 | ✓ |
| 未测不当零 | 热度轴旧一天 = 披露，不是静默回退 | `heat_stale=true` + `heat_asof=2026-12-07` | ✓ |
| 自检 | 时钟 10 腿 / 逐叶 12 腿 | 两个 selftest 全绿 | ✓ |

## 读数

- 时钟格：`RED_COOL`（bar 2026-12-08）
- 热度轴：COOL，但**只到 2026-12-07**（LHB 面落后一天，已印在页上）
- cap 面：`CAP_SOURCES_AGREE | book=ABOVE_CAP`，3/6 户在帽上，合计高出 1,311,053 元
- timeline verdict：`FACES_ARE_ONE_GENERATION_APART` → **`CAP_MET_ONCE_THEN_RELEVERAGED`**（24 个绑定会话 / 4 段合规 / 3 次反转）
- 逐叶面：`AHEAD_DAY_HAS_WEIGHT`，最大非金额移动 `/roster_audit/local_copies/0/laneside/value -18`

## 两条缺陷与修法

1. **时钟被旧面拖回一天**（`scripts/market_clock_call.py`）
   `asof = heat.asof or regime.asof` 让热度面（LHB 停 12-07）把整条时钟拖回 12-07，尽管政体面与纸盘导出面都已在 12-08。于是 cap 面停在 12-07、timeline 天天喊 STALE 而重跑治不好（r1850：静默回退的腿永远不显陈旧）。
   修法：bar 取两个面里最新的那天，旧的那轴带自己的日期与 `heat_stale` 旗；页面印一行披露。自检加 [9][10] 两腿（落后一天 → 取新面且旗为真；同一天 → 旗为假）。

2. **逐叶指纹与比对不是同一把尺子**（`scripts/etf_book_ahead_day_weight.py`）
   `check` 的 STALE 只看 `evidence_cutoff` 与 `one_book_day.to`。页面被重写（12-07/12-08 两页叶子 27100→27094）而 bar 没动时，`pub != cur` 落进 `CHECK FAILED`——一条**永远治不好的红**（r2611 族：指纹的口径必须和比较的口径是同一把尺子）。
   修法：对归一化内容（各级去掉 `generated/ts/elapsed_sec/wall_clock/built_at`）算 sha256 前 16 位，作为 `inputs` 写进面；check 先比指纹，不同 = STALE。自检加 [10][11][12] 三腿（只换戳不动 / 真改内容必动 / 只改顺序不动）。

## 已知缺口

- LHB 热度面（`Money02/data/lhb/lhb_detail.parquet`）停在 12-07，写手是 bm-a 车道的 `update_lhb`（本机 R31 诚实 no-op）。本机不改它，只披露。
- `limitup_broken_board_w2_tradable/sellability` 与 `divlowvol_panel_freshness` 三条红同源：astock 日线 12-08 的 bar 只落地 4521/5221 个文件，写手正确拒绝烘焙半根 bar（PENDING_SOURCE，rc=2）。等源落地后重跑即愈。
- `lane_source_truth` 的 moneyflow 面 SOURCE_DOWN（外部源关闭，r2594 已判）。
