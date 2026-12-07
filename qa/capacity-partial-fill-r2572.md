# QA · 容量第三杠杆 partial fill（r2572）

| 项 | 判据 | 结果 |
|---|---|---|
| 自检 | `python scripts\etf_book_capacity_partial_fill.py --selftest` | PASS 10/10 rc0 |
| 面检查 | `--check` | rc0 `{"ok": true, "problems": []}` verdict `PARTIAL_KEEPS_MORE_THAN_DEFER` |
| 恒等控制 | gate=0 对 `W.run_book` | `gate0_max_dev_N5=0.0` · `gate0_max_dev_N35=0.0`（bit for bit） |
| 面必填 | 顶层 `evidence_cutoff` | `2026-12-04` |
| 链腿 | `Tools\s6_chain_bmc.py --round=2572 --only=etf_book_capacity_partial_fill` | rc0 0.8s，check 输出 verdict 一致 |
| 冒烟腿 | 注册两条（selftest / check）| 两条命令本轮直接实跑均 rc0；全量冒烟本轮采用既有跑批结果 875/875 PASS（该批起跑早于注册，故新腿以直接实跑为证） |
| 无未来数据 | `s` 只用当根 amt + 当根意向 delta | 代码路径 `run_book_partial` 内 `amt.loc[d]`，selftest L2 钉住 s=cap/gate 后容量恰等于闸门 |
| 反引号/编码 | 文件 UTF-8 无 BOM，含中文 research 文档 | 无 |

## 已知不覆盖

* 未跑全量冒烟（采用在跑的既有批次结果，非本轮起跑）。
* 残距带入后续调仓的换手代价未单列（见 research 文档「没做」节）。
* 20M 闸门与 1% ADV 4.59M 的容量口径冲突仍未裁（r2567 遗留）。
