# rebal=10 这条臂买得进 2,000 万 / 5,000 万吗（r2735）

证据截止 **2026-12-10** · 生成 2026-12-11T04:31:41 · 判词 **ARM_UNDECIDABLE_AT_20M**

## 为什么量这个

r2726 写下这张预注册卡后没人消费（`research/WORK-BANK.json` 至今 28 张），供给面因此一直红着「无题可取」。成本那条腿已经结案：rebal=10 在自己的磁带上付 **5.29 bp/边**，门要 **16.33 bp** 才翻，余量 3.09 倍。剩下唯一能失败的是容量。

## 读数（同池等权无关，比较的是两臂自己）

| 本金 | rebal=10 净年化 | rebal=20 控制臂 | 差 (pp) | 现金权重 | 中位成交天数 |
|---|---|---|---|---|---|
| 2000 万 | 16.08% | 13.23% | +2.85 | 0.8% | 2.62 |
| 5000 万 | 12.06% | 10.31% | +1.75 | 2.9% | 6.47 |

## 五条判据逐条

| 本金 | H1 不输控制臂 | H2 ≥5% | H3 单名≤5% ADV | H4 中位≤3天 | H5 差异非噪声 | 结论 |
|---|---|---|---|---|---|---|
| 2000 万 | ✅ | ✅ | ✅ (5.000%) | ✅ | ❌ (p=0.115) | 不过 |
| 5000 万 | ✅ | ✅ | ✅ (5.000%) | ❌ | ❌ (p=0.127) | 不过 |

## 限制（照实写）

- one panel, one cutoff, N5 on R20 -- not a family sweep
- the gate is modeled as a proportional partial fill (r2572); a real desk may cross, work the order, or pay impact instead
- cost is each arm's own measured tape cost, not a stress multiple
- H5 tests whether the two arms differ at all; a significant gap does not say which one is right for the desk
- no ticket, no adoption, not investment advice
