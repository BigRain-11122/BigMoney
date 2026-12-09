# QA — cb_vs_etf_same_window（r2658）

## 完成判据

| 项 | 结论 | 证据 |
|---|---|---|
| 能跑 | 是 | `python scripts/cb_vs_etf_same_window.py run` 出 results/cb_vs_etf_same_window.json |
| 能看 | 是 | `research/CB-VS-ETF-SAME-WINDOW.md` |
| 能自检 | 是 | `selftest` 15 腿离线全绿 |
| 能核对 | 是 | `check` 从面重推判词，不重算书 |
| 判据冻结 | 是 | 阈值写死在模块常量，跑前确定 |
| 样本外 | 不适用 | 本面是两本已发布书的同窗对比，不新开判决窗 |
| 成本恒开 | 是 | 两边 10bp/边 |
| 随机基线 | 是 | 四臂含各自同池等权基准 |

## 判词

`WEAKER_BUT_NOT_THE_SAME_THING` — 转债书更弱（年化差 -4.42pp、夏普差 -0.484）但不与 ETF 同源（相关 0.077）——混合也没吃到可归因的增益（夏普 1.024，安慰剂 p=0.998）；注意混合夏普虽然略高于两者，但平移 p=0.998 说明那是任何对齐都拿得到的算术，不是两本书配合得好。
