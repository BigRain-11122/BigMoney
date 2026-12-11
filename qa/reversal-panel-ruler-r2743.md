# QA — 反转面的尺子：把「输入动了」和「读数错了」分开（r2743）

**轮次**：bm-c r2743 ｜ **类型**：修红（机制缺陷，非读数缺陷） ｜ **日期**：2026-12-11 09:4x

## 1. 症状（上轮冻结的复算）

`python scripts/stock_industry_neutral_reversal.py check`（r2742 分离进程 pid 39216）
退出时打印：

```
STALE / MISMATCH (30):
  ARM_MARKET_r20_oos_2024_plus.cagr -0.0508 -> -0.0479
  ARM_IND_DEMEAN_r20_oos_2024_plus.cagr -0.0929 -> -0.0905
  ARM_IND_RANK_r20_oos_2024_plus.cagr -0.0662 -> -0.0622
  control.ew_universe_full.cagr 0.0451 -> 0.0453
  ...（30 条，全部落在第 3-4 位小数）
```

而两边 `evidence_cutoff` 都是 **2026-12-10**——按旧判据，这是「同一输入、读数不一致」，
最坏的一类（非确定性）。

## 2. 根因：面板在发布后又写了三个小时

| 事实 | 读数 |
|---|---|
| 发布面 `generated` | 2026-12-11 **06:51:57** |
| `data/astock_daily/per/*.csv` 最后一批写入 | 2026-12-11 **09:00:45** |
| 06-09 点之间写入的文件数 | **772**（06 时 165 / 07 时 277 / 08 时 324 / 09 时 6） |
| 面板文件名 / 面里记的名字数 | 5,221 / 5,124 |

采集器（`update_astock_daily.py refresh`，pid 40444）在发布之后继续补票。**截止日没变
（12-10 仍是最后一根 bar），但面板的内容变了**——补进来的名字改变了等权对照的成员集，
进而改变了所有超额读数。旧 `check` 只量 `evidence_cutoff`，看不到这一层，于是把
「输入移动」读成「读数错」。

这是 r2611 判例族：**指纹的口径必须和比较的口径是同一把尺子**。这里比的是读数，
尺子量的却是日期。

## 3. 修法（三态）

1. **`panel_digest`**：`build()` 对 panel 的三个矩阵（close/open/vol）按 float64 归一
   （非有限值统一为 −1e308、列名与形状入哈希）算 sha256 前 16 位，写进面。
   重写但内容不变时哈希相同——量的是内容，不是字节 mtime。
2. **`_stale_reason(pub, cur)` 三态**：
   - `STALE_CUTOFF`：面板长出了新 bar；
   - `STALE_CONTENT`：同日、但面板字节动了；
   - `None`：可比，才进入逐位读数比对（原逻辑不变）。
   老面（无 digest）保持可比 = 向后兼容。
3. **`check()` 在 STALE 时返回 rc=3** 并打印 `STALE:` 词——链的契约是
   「只有 STALE 才付一次重推」（r1850/r2475）；缺陷仍是 rc=1。
4. **`panel-check` 新模式**：只读面板、不算回测（I/O ~2 分钟），回答「面板有没有动」。
   全量 `check` 要重推整本书（~17 分钟），不能做每轮的链税。

## 4. 证据

| 项 | 结果 |
|---|---|
| `--selftest` | **24/24 PASS**（新增 6 腿：L19 同内容同哈希 / L20 改一格哈希变 / L21 同日换内容→`STALE_CONTENT` 而非 MISMATCH / L22 cutoff 移动→`STALE_CUTOFF` / L23 两面相同→可比 / L24 老面无 digest→可比） |
| `py_compile` | rc=0（脚本 / 链 / 冒烟三件） |
| 链自检 `Tools/s6_chain_bmc.py --selftest` | **20/20 PASS**（新腿名唯一、可解析） |
| 链腿登记 | 新增 `("industry_neutral_reversal_panel", panel-check, run)`，位于 `cash_carry` 之后 |
| 冒烟腿登记 | 新增 1 腿跑 `--selftest`（不跑 17 分钟的 check），918 → 919 |
| `run`（新面板重推） | 见 §5 的发布读数 |
| `panel-check`（run 之后） | 应 rc=0（digest 与 dedup 后的面板一致） |

## 5. 读数换代（同一截止日、新面板）

详见 `results/stock_industry_neutral_reversal.json`。方向：新补的名字让等权对照与各臂
同时小幅上移，**没有任何一条越过 5pp 门**，判词保持 `REVERSAL_HAS_NO_EDGE_ANYWHERE`。

## 6. 自捕

- 首版把 `panel_check()` 写在 `check()` 之后调用 `build()` 的导入路径上，`pd`/`np`
  在模块级已导入，但 `SC.load_universe()` 的重活仍会跑——所以才需要独立的 I/O-only
  门；否则链上又是一条 17 分钟的腿。
- `run` 的分离启动用了 `pythonw + RedirectStandardOutput`，Python 3.13 下重定向文件
  未即时创建（进程在跑、内存 3.3GB），改以 JSON 面 mtime 判活；下一轮沿用
  `Start-Process pythonw` + 产物 mtime 探活即可，不再依赖 stdout 文件存在。
