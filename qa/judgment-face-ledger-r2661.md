# QA — 判决面总账 r2661

## 完成判据

| 项 | 判据 | 实测 | 通过 |
|---|---|---|---|
| 能跑 | `python scripts/judgment_face_ledger.py run` rc=0 | rc=0，24 面 / 14,856 JSON | ✓ |
| 能看 | 产出 `research/JUDGMENT-FACE-LEDGER.md` 一页纸 | 三态表 + 24 面清单 + 三条发现 | ✓ |
| 能用 | `find <key>` 一条命令回答「这本书判过没有」 | `find rev_osc` rc=0；`find cn_soe` rc=0 | ✓ |
| 不重算 | 数字一律从生产者面读，本面不重跑任何一本书 | 无 pandas / 无网络 / 无引擎 import | ✓ |
| 不猜判词 | 三态 `ADMITTED/NEGATIVE/UNPARSED`，`UNPARSED` 不当零 | 2 张 theme_judge 面 → UNPARSED | ✓ |
| 拦住要说清 | 每格印 `line` / `bootstrap_ci` / `entries<N>` / `trades<N>` | SOE_REPAIR → `entries<30`（13 次入场） | ✓ |
| 会陈旧 | `check` 从生产者重推，逐面七字段比对 | rc=0，24 面全部 match | ✓ |
| 坏命令不落默认分支 | 未识别子命令 rc=2 且不写盘 | `nosuchcmd` → rc=2 | ✓ |
| 自检 | `selftest` 全过 | 17/17 rc=0 | ✓ |

## 命令记录

```
python scripts\judgment_face_ledger.py selftest  -> SELFTEST 17/17 rc=0
python scripts\judgment_face_ledger.py run       -> 24 faces (admitted 4 / negative 18 / unparsed 2) rc=0
python scripts\judgment_face_ledger.py check     -> CHECK OK: 24 faces match their producer documents rc=0
python scripts\judgment_face_ledger.py find rev_osc  -> NEGATIVE REV_OSC_STOCK_P1 gap -13.2120 blocked_by line,bootstrap_ci rc=0
python scripts\judgment_face_ledger.py find cn_soe   -> NEGATIVE CN_SOE_ETF_P1 SOE_REPAIR +0.2285 blocked_by entries<30 rc=0
python scripts\judgment_face_ledger.py nosuchcmd     -> unknown command rc=2
```

## 读数

- 面数：24（判过 4 / 判负 18 / 结构不同 2）
- r2660 的 `rev_osc_std = UNMEASURED` **被本面更正**：`results/rev_osc/p1_results.json` 是它的判词，
  七格全不过线（线 13.5951），纸盘在跑的 `FY_BG_TP8` 读 sharpe −0.219 / 年化 −1.44% / 回撤 −57.19%。

## 已知缺口

- 只认标准 `gates` 结构；两张 theme_judge 面（家族级结案散文）读不了，标 `UNPARSED`，不标「未测」。
- 只扫 `results/` 深度 ≤2；49 个 JSON 读不出（坏文件/编码）未计入，面数只会更多。
- 本面不评价旧判决今天还成不成立（`evidence_cutoff` 多为 09-22/09-28/09-30），只回答「判过没有、判词是什么」。
- 总账本身尚未接进 S6 链与资本板消费面（CONTENTION 轮只做新增文件面），接线留给非竞争轮。
