# r2582 — 溢价历史面板推进到 2026-12-07（并修两条同尺/未证判据）

轮次：bm-c r2582（2026-12-07 19:1x–19:4x）
上游：r2581 addendum 挂出的唯一开放红字「`results/etf_premium/premium_history.csv` 尾日 2026-12-04，而当日快照已落 12-07 → 两个溢价面报 `n=790 vs history 789`、`latest 7.32 vs 8.05`；本链与 scripts/Tools 里查不到写这张历史表的写手」。

## 一、r2581 那条诊断是错的：写手一直存在

`premium_history.csv` 的唯一生产者 = `scripts/etf_book_premium_percentile.py`
（`HIST` 常量 L52 + `write_hist()` L781–787 全文重写 + `run()` L825 调用；
r2207/r2370 两次历史推进都是跑它，见 `.codely-cli/tmp/closeout_r2207.py` 与 `research/HANDOVER.md` L1114）。

r2581 之所以「查不到」，是因为它按字面量 `premium_history` 检索脚本，而写手用 `HIST` 常量；
消费者（persistence/forward）通过 `import etf_book_premium_percentile as pp` 读同一个常量。
**教训（已入本轮报告）：面缺写手之前先查「同名常量 + import」，别只查文件名。**

## 二、本轮做了什么

| 步骤 | 命令 | 结果 |
|---|---|---|
| ① 推进历史面 | `python scripts\etf_book_premium_percentile.py run --no-fetch` | rc0；历史 **6566 → 6571 行**，尾日 **2026-12-04 → 2026-12-07**（5 只腿各一行） |
| ② 复核生产者 | `... percentile.py check` | rc0 `OK (5 legs, 6571 observations)` |
| ③ 持久性面 | `... premium_persistence.py run` / `check` | rc0 / rc0 `CHECK_OK`；159519 **n=790**（与历史一致，r2581 的红消失） |
| ④ 前向面 | `... premium_forward.py run` / `check` | rc0 / rc0 `OK: re-derives from premium_history.csv`；`HIGH_PREMIUM_PAYS (h=20)`，rank-IC **+0.012** |
| ⑤ 相位面 | `... premium_phases.py run` / `check` | rc0 / rc0 `OK {'phases': 4, 'positive_phases': 4, 'median_pp': 6.54}` |
| ⑥ 换腿面 | `... premium_swap.py sheet` / `--check` | rc0（as_of **2026-12-07**，`SWAP_ADVISED`，net premium 3,927.2 / saving 3,689.9 CNY，1 只腿建议换）/ rc0 |

要点：12-07 这根 bar 的净值分母来自 **2026-12-01**（`data/etf_premium/snap/2026-12-07.navok.json`
= `{"session":"2026-12-07","codes":null,"nav":null}`，今天净值尚未发布），
所以今天读到的溢价里有 3 个交易日的净值滞后——这正是 persistence 面
`clean vs excluded` 那 29 个会话在做的事，不是缺陷。

## 三、两条代码修正（`scripts/etf_book_premium_choice.py`）

### 1) p* 用两把尺子（L1008–1013 / L1034）

发布侧在 `build()` L534 用**未舍入**的 give-up（`amount x |gap| x slope`）解 `p*`，
而校验侧 L1034 用 face 上**印成 2 位小数**的 `giveup_cny_per_window` 回解 →
同一根 bar 上 6 位小数的概率差 1e-6 被判成缺陷（159655/B：`0.036925 vs 0.036926`）。
正法=校验侧改用重算出的未舍入 give-up（与发布侧同一个输入），印出来的 CNY 差仍走原来的
0.5/1e-3 容差门。**「拿印出来的数去回解印出来的概率」= 两把尺子量一件事（r1934 同族）。**

### 2) 「未证」被当成「否」（L1068）

证据面（`results/etf_nav/source_dating.json`）没有某只腿的行时，face 按设计写
`premium_is_session_native = None`（未证）。校验侧却把它和强制的 `False` 比，
于是「证据面落在更早一个板块日」这种**面自己已经诚实披露**的状态，
每只腿都会多报一条缺陷。正法=没有证据行就期望 `None`。

自检：`--selftest` **51/51 PASS**（两条修正后仍全过）。

## 四、本轮未清（如实）

`etf_book_premium_choice.py --check` 仍 **rc2**，只剩一条：

```
STALE nav evidence is other session (source_dating.json)
```

机理：`results/etf_nav/source_dating.json` 的 `board_session = 2026-12-04`
——净值板块文件 `2026-12-07.navok.json` 的 `codes/nav` 都是 `null`（今晚净值未发布），
dating 面于是退到最后一个有值的板块（12-04）并如实这么署名；
而 choice 是按 12-07 定价的，所以它拒绝把今天的溢价分母称作「本场净值」。
这是**环境态**（等今晚净值落盘）而不是代码缺陷：净值一到，重跑
`python scripts\etf_nav_source_dating.py run` + `etf_book_premium_choice.py --if-stale` 即自愈。
本轮没有为了变绿去改 dating 面的会话语义（那会把「板块没值」洗成「同场」）。

## 五、可复核命令

```
python scripts\etf_book_premium_percentile.py check      # OK 5 legs / 6571 observations
python scripts\etf_book_premium_persistence.py check     # CHECK_OK
python scripts\etf_book_premium_forward.py check         # OK re-derives from premium_history.csv
python scripts\etf_book_premium_phases.py check          # OK 4 phases / median 6.54pp
python scripts\etf_book_premium_swap.py --check          # ok true / as_of 2026-12-07
python scripts\etf_book_premium_choice.py --selftest     # 51/51
```
