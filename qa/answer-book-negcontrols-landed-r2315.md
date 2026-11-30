# 答案簿两条负控落地：从「只会说没问题」变成会点名的控制（r2315 bm-c）

承 r2312-c2（`qa/smoke-negcontrol-vacuity-r2312c2.md`）量到的缺陷与它给出的补丁。那一窗同树另有
宿主在改 `smoke_test.py`，只落了测量面；本窗 contention rc=0 PEER_IDLE_ALIVE（对端 pid 52748 空闲
1972min、0 次共享面写入），补丁一步落。

## 改了什么

`smoke_test.py`（两条负控，约 16938 行起）：

- 两条控制各自带上**页面实际印出的那一代次**（`LIVE-latest.json` → `answer_book.generated`）。
  理由：页面在答案簿之前写（r1781 链序），活树里 `generated` 经常不等，谓词在代次守卫处
  `return`，控制跑不到它要问的那一步。
- 两条控制各自带上**自己的 CANDIDATE 行**。理由：控制只覆盖 `to_order`、`rows` 仍取答案簿，
  一张卡改判离开 CANDIDATE 就会再次静默（r1311「沉默被读成达标」）。
- 断言从 `len(...) >= 1` 收紧到**点名那一句 + 点名的对象**：
  `any("does not say" in p and "券商专线没通" in p)` / `any("drops its price" in p)`。
  旧断言下一条与本卡无关的话（如「没有印今天能下单几条」）就能判绿——r2312-c2 已实证。

`scripts/smoke_negcontrol_vacuity.py`（测量面跟着改，否则它会一直给已修好的套件记账）：

- 每条控制新增 `fix_fingerprint`；套件里出现该形状时，按**套件现在的样子**跑（而不是照着旧副本跑），
  于是 verdict 从 `VACUOUS_AND_FIX_SPEAKS` 变 `PUBLISHED_CONTROLS_SPEAK`。
- 反过来：补丁被撤，指纹失配 → 回到 `VACUOUS_AND_FIX_SPEAKS` → `check` 与已发布面不等 → rc4。
  回归是红的，不是静默绿。
- 只有控制**真的沉默**时才写 `silence_cause`（原先沉默与否都挂一条「代次短路」成因，
  等于同一行两个判词，r2226 族）。
- 自检 13 → 15 腿：新增「fix 指纹不匹配改前的调用形状」「盘上套件确实带着这条 fix」。

## 证据

| 命令 | 结果 |
|---|---|
| `python -c` 直调两条控制（改后形状） | `["section does not say '券商专线没通' is what blocks basis_timing_size"]` / `["section quotes the obstacle for census_commodity but drops its price ('值得一次复验')", ...]` |
| 同上，正向腿（无覆盖） | `[]` —— 页面与答案簿的原样一致没有被改动 |
| `python scripts/smoke_negcontrol_vacuity.py selftest` | 15/15，rc0 |
| `python scripts/smoke_negcontrol_vacuity.py run` | `verdict=PUBLISHED_CONTROLS_SPEAK`，两卡 `published_silent=false`、`cause=[]`，rc0 |
| `python scripts/smoke_negcontrol_vacuity.py check` | 与已发布面一致，rc0 |
| 全量冒烟 | 见 `logs/smoke_r2315.out.txt` / `logs/smoke_legs.json`（本文件写完时仍在跑，结果按轮报告为准） |

## 没做的事（如实记）

- 两条红之外的红未在本轮处理。
- CEO 页（`docs/live_usage/LIVE-latest.*`）本轮**未重画**：它与答案簿错开一代，按 r1781 的规矩
  由页面自己印出它引的那一代，缺的不是数字而是更新一趟；重画需要先跑完冒烟，避免边跑边改共享面。
- S6 全链（400+ 腿）本轮未跑完，只跑了本面自己的 `check` 腿（与链上同一命令）。
