# 验收：封住涨停的第二天买不买得到（r2249-contention，bm-c）

对象：`scripts/zt_seal_entry_reality.py` + `results/zt_seal_entry_reality.json`
+ `research/ZT-SEAL-ENTRY-REALITY.md`

起因：上一面（`research/ZT-POOL-FIRST-READER.md`，r2248）量出「封住 +104.33 bp / 炸板 -192.90 bp」，
但那一条腿是**收盘封板价买入→次日收盘卖出**。封住的股票在收盘时正排队（面板自己印着封板资金），
那个价没有人卖。本轮问的是下一句：**只在次日开盘才能成交的人，还剩下多少？**

## 一、可运行（实物判据）

| 项 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/zt_seal_entry_reality.py --selftest` | `selftest 22/22`，rc=0 |
| 生成 | `python scripts/zt_seal_entry_reality.py --write` | rc=0，写出 JSON + MD |
| 复算 | `python scripts/zt_seal_entry_reality.py --check` | `CHECK OK ... 2047 pairs`，rc=0 |
| 负控 1 | 页面上把 143.69 改成 143.79 | rc=3 `reader face differs at line 8` |
| 负控 2 | JSON 里把 `seal.A_close_to_close.mean_bp` 改成 999 | rc=3 `machine face 999.0 vs recomputed 143.69` |
| 负控 3 | 伪造 `inputs.zt` digest | rc=3 `STALE FACE_BEHIND_INPUT: panel digest changed` |

三条负控实跑后各自还原，rc 回 0；还原后 `--check` 逐字节相符。

## 二、数字（会话级等权，成本 13.041 bp/边＝往返 26.082 bp）

| 腿 | 对数 | 会话 | 均值 bp | t | MDE bp |
|---|---|---|---|---|---|
| 封住 收盘→次日收盘（已发布口径） | 2047 | 36 | +143.69 | 3.50 | 115.17 |
| 封住 收盘→次日开盘 | 2047 | 36 | **+183.57** | 8.79 | 58.50 |
| 封住 次日开盘→次日收盘 | 2047 | 36 | -34.75 | -1.04 | 94.00 |
| 封住 可买子集（开盘不在涨停价） | 1837 | 36 | **-7.64** | -0.20 | 106.35 |
| 炸板 收盘→次日收盘（已发布口径） | 982 | 36 | -150.63 | -3.15 | 134.10 |
| 炸板 收盘→次日开盘 | 982 | 36 | -199.69 | -8.13 | 68.83 |
| 炸板 次日开盘→次日收盘 | 982 | 36 | +52.49 | 1.15 | 127.67 |

判词 `SEAL_PREMIUM_IS_THE_OPEN_NOT_THE_DAY`：封住的那一截收成全部落在隔夜竞价（+183.57 bp，
t=8.79），开盘之后可成交的那一段是 -7.64 bp，扣往返成本 -33.72 bp。

## 三、与已发布面的对账（这一步决定「不同」是窗口差还是错）

用已发布面**自己的数据源**（`data/astock_daily/_panel_cache_v1.parquet`，止于 2026-11-20）与它自己的
会话级口径重算：封住 **+104.33 bp**（1,663 对 / 31 会话）、炸板 **-192.90 bp**（810 对 / 31 会话）
→ 与 `results/zt_pool_first_reader.json` 逐位相符（`reconcile.matches_published = true`）。

本面读的是逐股文件 `data/astock_daily/per/`（已到 2026-11-27，配对止于 11-26），因此多出 11-20 之后
的 5 个会话、并在原窗口上多一对（11-20→11-23）。两处数字的差全部由窗口解释，这一点由上面的
逐位复现证明，不是口径分歧。

## 四、容量

- 封板资金中位 48.8 百万元（p25 26.1 / p75 83.7）＝收盘价那一笔买入要排在后面的钱。
- 次日开盘可吃的量：单名成交额的 1%，中位 675 万元；一整日所有可买名字合计中位 417.1 百万元。
- 结论：这条道的约束是入场价，不是流动性。

## 五、边界（未做，如实）

- 未改 `scripts/zt_pool_first_reader.py`、`scripts/update_zt_pool.py`、任何既有 `results/` 面、
  `Tools/s6_chain_bmc.py`、`smoke_test.py`、`knowledge/METHODOLOGY_ASSETS.md`。
- 未接 S6 链尾、未跑全量冒烟（本轮竞争探针 rc=3：同机交互宿主 pid 52748 存活并持有共享面；
  按 r1907/r1927 只做新增文件面）。
- 未写 `state-bm-c.json` 轮号与心跳（同上，peer 持有该两面）。
- 成交假设：次日开盘价成交，未计集合竞价排队与滑点；「可买子集」只剔除了开盘即涨停的名字，
  开盘后瞬间封死的名字仍可能买不到，本面没有更细的可成交性证据。
- 炸板侧的 +52.49 bp 会话级 t=1.15，样本（36 会话）与 MDE（127.67 bp）都不足以支持任何判词；
  且 A 股个股不能融券，那条腿只有拿到券才存在。
- 会话 36 个（前向积累自 2026-10-08），任何 5bp 级结论都超出这份面板的分辨率（T-67 §2：预测值面
  需 12 个月前向史）。
