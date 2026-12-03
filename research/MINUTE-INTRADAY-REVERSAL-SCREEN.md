# 分钟级日内反转 · 廉价初筛

生成 2026-12-03T16:45:55+08:00｜数据截止 2026-12-02｜块长 15 分钟｜单边成本 3.0bp

**判词 NO_EDGE_AFTER_COST**

## 池化读数

- 相邻块收益相关 r=0.1022（t=6.22，n=3666）
- 反转臂毛收益 -1.63bp/块，扣往返 6.0bp 后净 -7.63bp/块
- 置换零假设 p=0.9191（日内块序打乱 1000 次）

## 逐标的

| 标的 | 天数 | n | r | t | 净 bp/块 | 置换 p |
|---|---|---|---|---|---|---|
| 510050 | 50 | 650 | 0.0676 | 1.73 | -6.74 | 0.8911 |
| 510300 | 50 | 650 | 0.0942 | 2.41 | -7.26 | 0.8761 |
| 510500 | 50 | 650 | 0.1161 | 2.98 | -8.87 | 0.8691 |
| 511010 | 8 | 104 | -0.009 | -0.09 | -5.99 | 0.1309 |
| 511880 | 8 | 104 | -0.1181 | -1.2 | -6.0 | 0.4086 |
| 511990 | 8 | 104 | -0.2196 | -2.27 | -5.98 | 0.001 |
| 512100 | 50 | 650 | 0.1091 | 2.79 | -9.46 | 0.8601 |
| 513100 | 0 | — | — | — | — | 样本不足 |
| 518880 | 8 | 104 | 0.0162 | 0.16 | -7.16 | 0.6454 |
| 588000 | 50 | 650 | 0.0972 | 2.49 | -6.69 | 0.3996 |

## 对照臂：开盘动能是否延续到尾盘

r=0.0026（t=0.04，n=282），同向收益 -8.66bp/日

## 局限（读结论前必读）

- five broad-base ETFs only; the panel starts 2026-09-15 (forward-accumulated, so this is a screen on ~50 sessions, not a multi-year sample)
- complete-day filter keeps days with every block present; early sessions with a late start are dropped, which can bias toward quiet days
- cost_bp_side is a placeholder for ETF round-trip friction; the block cadence implies one round trip per block, which is aggressive and is why the net column is the one to read
- the permutation null only breaks ordering inside a day; regime persistence across days is not addressed

证据：`results\minute_intraday_reversal_screen.json`
