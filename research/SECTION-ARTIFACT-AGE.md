# 页面落后节的「写者」是谁、最后一次写是什么时候

**面**：`scripts/section_artifact_age.py` → `results/section_artifact_age.json`
**判据**：只点名，不改任何上游面的判词。
**测量时点**：2026-12-02T15:1x（bm-c · round 2383）

## 为什么要有这一面

`scripts/live_book_section_bars.py` 已经回答了「页面 75 个带日期的节里，有几节不
在页头那根 bar 上」，它给出 6 节落后（最差 `alias_census` 落后 10 个交易日）。
但那句话之后读者会立刻问第二句：**让这个数字出现的那个东西，今天写过吗？**

一节停在旧 bar 有两种完全不同的原因，处置也完全不同：

- **A 写者没跑**：artifact 的 mtime 早于页面 → 这是可以催的活。
- **B 写者跑过、结果就是这样**：artifact 新于页面而 bar 仍是旧的 → 催不动，也不该催。

`live_book_section_bars` 只量了 bar，量不到 mtime，所以两种原因在它那里长得一样。

## 读数（6 节逐个点名）

| 落后交易日 | 节 | 写者 artifact | artifact 最后写入 | 判读 |
|---|---|---|---|---|
| 10 | `alias_census` | `results/etf_alias_census.json` | 2026-11-18T02:00 | 写者没跑 |
| 10 | `harvest_census` | `results/etf_swap_harvest_census.json` | 2026-11-19T21:59 | 写者没跑 |
| 8 | `alias_stability` | `results/etf_alias_stability.json` | 2026-11-19T21:00 | 写者没跑 |
| 8 | `era_capacity` | 无面自报这个键 | — | 没有写者点名 |
| 7 | `closed_axes` | 无面自报这个键 | — | 没有写者点名 |
| 3 | `width_fit` | 无面自报这个键 | — | 没有写者点名 |

## 最硬的那一条：腿绿着，面停着

同一轮（r2383）里这三条 S6 腿**都返回 rc0**：

```
0 alias_census      17.6s {"ok": true, "problems": [], "families": 41, "chains": 40}
0 harvest_census     0.2s CHECK OK problems=[] rows=1076 measured=834
0 alias_stability    0.3s {"artifact": "etf_alias_stability", "ok": true, ...}
```

而它们的 artifact 分别是 11-18 / 11-19 / 11-19 写的 —— 落后 8~10 个交易日。
**check 只重算自己那张面，于是「我落后了」这个状态在它们的词表里根本不存在**
（r2324 `present ≠ current`、r1850「自检只重算自己」、r1935 同族，这是同一条根
在这个家族上的又一次落地）。任何按「腿 rc0 就算新鲜」读链路的人都会把这三节
当成今天的数。

## 未做（如实）

- **没有改这三张面自己的新鲜度探针**。正法是让它们的 check 去问外部锚（面板
  cutoff / 页面 headline_bar），而不是只重算自己 —— 那是共享面改动，留给一整轮
  干净的窗，本轮只把「沉默变成可数」。
- **`era_capacity` / `closed_axes` / `width_fit` 三节仍是无写者点名状态**：它们
  的面或没有 `artifact` 字段、或键名与节名不同源。这里**不猜映射**（指错文件比
  不指更坏），只如实印「没有写者点名」。
- 本面尚未接链腿（本轮末尾接）；无 CEO 页张贴。

## 复现

```
python scripts\section_artifact_age.py run       # 落面
python scripts\section_artifact_age.py check     # 与上游面逐键比对，漂移即 rc3 STALE
python scripts\section_artifact_age.py selftest  # 7/7（含负控：键名只尾匹配才算认领）
```

负控实锚：把面里 `n_off_headline` 手改成 5 → `STALE: page face now counts 6 …`
rc3，按字节还原后 rc0。
