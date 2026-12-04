# QA — the top-200 Thursday cell is decided, and its first two nulls were wrong (r2457)

Product: `scripts/etf_top200_overnight_cell.py`（run/check/selftest）· `results/etf_top200_overnight_cell.json` ·
`research/PREREG-20261204-ETF-TOP200-OVERNIGHT.md`（先写好再跑）· `research/ETF-TOP200-OVERNIGHT.md` ·
`Tools/s6_chain_bmc.py` 一条新腿。

## What was asked

r2454 父面（`etf_weekday_overnight`）在**全池**上判 NO_EDGE，只把 top-200 的周四夜 −10.18 bp（t=−2.90）印成
**诊断**，因为那一档是按 2020-2026 全窗均值成交额排的（含未来）。父面的冻结判据写明：这一档只够
下一轮**独立预注册**。本格就是那一轮。

## What changed

| file | change |
|---|---|
| `research/PREREG-…-TOP200-OVERNIGHT.md` | 冻结四腿（t≤−3.0 / 置换 p≤0.01 / 净≥+2.0 pp / ≥5 年为负）、α 机制=③ 制度性现金流、出场轴=① 策略自有（周五开盘买回） |
| `scripts/etf_top200_overnight_cell.py` | 滚动 60 日 ADV 因果排名（每夜用 t−1 为止的成交额）、日横截面均值序列、随机 5 日块子集置换 N=1000、check 重 derive 冻结谓词与年计数、selftest 8 腿 |
| `Tools/s6_chain_bmc.py` | `etf_top200_overnight_cell`（check/run 对），15.4s 重建 |
| `research/ETF-TOP200-OVERNIGHT.md` | 判决 + 三把尺子并列 + 两个自捕 |

## Verdict

**NO_EDGE**：因果 top200 周四夜 **−8.38 bp**（t=−2.68，置换 **p=0.015**，n=328，7/7 年为负，净 **+2.80 pp/年**）。
两个统计门都紧贴未过（t 要 −3.0 得 −2.68；p 要 0.01 得 0.015）。禁挪门，按冻结判据出 NO_EDGE。

旁证两面（只印不判）：静态（含未来）top200 −7.10 bp（t=−2.35）、static top50 −1.65 bp（t=−0.59）
→ **前视修正没有杀死效应**，父面的 tier 诊断不是挑未来的产物。

## Two of my own nulls were wrong, caught in the round

1. 第一版 `perm_p` 打乱的是**周四序列本身**——任何重排保持均值，−8.38 bp 的真缺口被读成 **p=0.5045**。
   运行一次就暴露（p 与 t 严重矛盾）。
2. 第二版改成**循环平移整个日历**——平移 5 的倍数会读回同一批周四，周期为 5 的植入效应**永远测不出**；
   selftest 正控当场红（planted p=0.179，应为 ≈0.005）。
   最终=**同规模随机 5 日块子集**（随机化日历、保留局部自相关），planted 0.005 / flat 0.64。

## Evidence

- `python scripts/etf_top200_overnight_cell.py selftest` → **8/8 PASS**：四条谓词腿（干净过→GO / t=−1.2→不过 /
  p=0.20→不过 / 3/7 负年→不过）+ 置换正负控 + 三条驱动**真 check()** 的腿（漂移→rc2 且说 STALE /
  当面→rc0 / 手改 verdict→rc3 说 disagrees）。
- `check` 实跑：`check ok: NO_EDGE, Thu -8.38 bp t=-2.682 p=0.015, 7/7 negative years (panel 2026-12-03 == face 2026-12-03)` rc0。
- 链：`--selftest` **19/19 PASS**；`--only=etf_top200_overnight_cell --round=2457` → **1/1 rc0**（0.5s）。
- 链契约词审计面按设计刷新：`run` → n_legs=**462** / n_writer=203 / 0 permanent red；`--check` → ok=true，n_current=13。
- 面里记了 prereg 的 sha256 + mtime，check 会拒收无 prereg 的面（证明判据早于读数）。

## Not done (honest)

- 全量冒烟在飞，本轮**未等它**（detached `results/_smoke_r2457.out.txt`），下轮采信。
- 通道成本腿（把 3.0 bp 换成实测免佣 ETF 成本）未做——已写进 res7 的下一个里程碑。
- 不做月内位置分解、不试其他 k/其他夜晚（跑到达标为止的防线）。
