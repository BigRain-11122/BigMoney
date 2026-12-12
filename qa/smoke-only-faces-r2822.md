# QA — r2822 两枚「冒烟绿但没人刷新」的面交给链

日期：2026-12-12 18:2x（Asia/Shanghai）｜机器：bm-c｜轮：2822

## 一句话

冒烟对这两个面一直是绿的，因为**它们的 check 说「我旧了」却退出 0**、而且**链上根本没有能刷新它们的腿**——
r2821 的 UNVERIFIED 与 `three_book_size_tape` 的三根 bar 都在这个洞里。本轮把两件事一起补上：退出码与腿。

## 症状与根因

| 面 | 症状 | 根因 |
|---|---|---|
| `scripts/idx_fut_proxy_noise.py` | r2736、r2821 连续两张冒烟把它记为 UNVERIFIED（"它比较的面在跑的过程中被重写"） | 它的读数由期货/指数/ETF 三个面板定价，链上没有任何腿重算它（r1322 族） |
| `scripts/three_book_size_tape.py` | 面停在 2026-12-07，而账面 bar 已到 12-11；冒烟腿打印 `STALE_PANEL ... (chain will refresh)` 却判 PASS | ①没有链腿；②`check()` 在 STALE 分支 **`return 0`**，而链的 `run_leg` 只认「stale 字样 + 非零退出」（r2766）——就算声明了刷新也永远付不起 |

## 改动

1. `scripts/three_book_size_tape.py`
   - `check()` 的 `STALE_PANEL` 分支：`return 0` → **`return 2`**（词不变，链能认）。
   - 新增自检腿 11：把 `derive` 换成一个只改 `evidence_cutoff` 的假函数，断言 `check()` 以 `rc=2` 退出；
     **不写盘、不碰真面**（第一版想伪造盘上的 face，会改真文件，弃）。
2. `Tools/s6_chain_bmc.py`（单源 LEGS，bm-a/bm-c 共用）
   - `("idx_fut_proxy_noise", ["...","--check"], ["..."])`——放在 `update_futures` / `update_index_daily` 之后（它的三个输入面板在这两条腿里刷新）。
   - `("three_book_size_tape", ["...","check"], ["...","run"])`——放在 `three_book_wallet` 族旁（r2202 同一类事的续篇）。
   - NLEGS 571 → **573**（链自检 20/20，腿名唯一）。

## 验证（全部实弹）

| 项 | 证据 |
|---|---|
| 链自检 | `python Tools\s6_chain_bmc.py --selftest` → **20/20 PASS** |
| 面自检 | `python scripts\three_book_size_tape.py selftest` → **12/12 PASS**（92.7s；新腿 `face=True rc=2`） |
| 新腿实弹 | `--only=idx_fut_proxy_noise,three_book_size_tape` rc0：<br>· idx_fut **CHECK_OK 0.5s**（`PROXY_NOT_A_SUBSTITUTE re-derived byte-for-byte`）<br>· tape **134.6s**，含 **+refresh(rc=0, 44.0s)**，刷新后 **CHECK OK**：`ROLLING_RULER_ADDS_LEVERAGE_IN_STRESS today=0.4981/0.4442 cagr_gap=+1.52pp stress_lev_gap=+0.1904` |
| 面推进 | `results/three_book_size_tape.json` 的 `evidence_cutoff` 2026-12-07 → **2026-12-11** |
| 链记录 | `results/_r2822bmc_s6_chain.only-idx_fut_proxy_noise-three_book_size_tape.json`（scope 标注，不覆盖全链记录，r1186） |

## 诚实边界

- 全量冒烟本轮**未重跑**（18:08:30 那张 959/959 全绿是在这些改动**之前**完成的）；改动后只有两腿定向实弹与两枚自检。
  下一次全量冒烟才是这两条新腿"在 959 条里也绿"的第一张证据——但注意 tape 的 check 每交易日会先用 rc2 报 STALE，再由链刷新（这正是设计）。
- `three_book_size_tape` 的消费者 `scripts/three_book_size_units.py` **同为冒烟独有、同样没有链腿**，本轮未接；它读 tape 的面，
  下一根 bar 就会旧。已记入 state `not_done` 与下轮指针。
- tape 的 check 要 **54s**（重算三本书），是全族最贵的 check；廉价面板戳（先比 sha16 再决定要不要重算）留待下一轮。
- 冒烟独有面的全量清单是**量测**不是判决：280 个冒烟 product 脚本里 70 个无链腿，多数是工具与静态探针
  （`results/_r2822_smoke_only_faces.py` 逐条列出，带 `face_on_disk`）；本轮只处理了其中被实测证明会旧的两枚。
