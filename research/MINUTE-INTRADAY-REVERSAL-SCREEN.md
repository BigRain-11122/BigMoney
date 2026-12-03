# 分钟级日内反转 · 廉价初筛

生成 2026-12-03T17:23:24+08:00｜数据截止 2026-12-02｜块长 15 分钟｜单边成本 3.0bp

**判词 NO_EDGE_AFTER_COST**

## 池化读数

- 相邻块收益相关 r=0.0821（t=5.18，n=3948）
- 反转臂毛收益 -1.06bp/块，扣往返 6.0bp 后净 -7.06bp/块
- 置换零假设 p=0.8292（日内块序打乱 1000 次）

## 逐标的

| 标的 | 天数 | n | r | t | 净 bp/块 | 置换 p |
|---|---|---|---|---|---|---|
| 510050 | 50 | 700 | 0.0907 | 2.41 | -6.09 | 0.6294 |
| 510300 | 50 | 700 | 0.0927 | 2.46 | -6.85 | 0.8891 |
| 510500 | 50 | 700 | 0.0733 | 1.94 | -7.94 | 0.8052 |
| 511010 | 8 | 112 | -0.1431 | -1.52 | -5.98 | 0.1728 |
| 511880 | 8 | 112 | -0.0991 | -1.04 | -5.98 | 0.0559 |
| 511990 | 8 | 112 | -0.3053 | -3.36 | -5.98 | 0.004 |
| 512100 | 50 | 700 | 0.0731 | 1.94 | -8.01 | 0.7103 |
| 513100 | 0 | — | — | — | — | 样本不足 |
| 518880 | 8 | 112 | 0.1224 | 1.29 | -7.45 | 0.7313 |
| 588000 | 50 | 700 | 0.0868 | 2.3 | -6.86 | 0.4466 |

## 对照臂：开盘动能是否延续到尾盘

r=0.0021（t=0.03，n=282），同向收益 -7.64bp/日

## 局限（读结论前必读）

- five broad-base ETFs only; the panel starts 2026-09-15 (forward-accumulated, so this is a screen on ~50 sessions, not a multi-year sample)
- complete-day filter keeps days with every block present; early sessions with a late start are dropped, which can bias toward quiet days
- cost_bp_side is a placeholder for ETF round-trip friction; the block cadence implies one round trip per block, which is aggressive and is why the net column is the one to read
- the permutation null only breaks ordering inside a day; regime persistence across days is not addressed

证据：`results\minute_intraday_reversal_screen.json`
