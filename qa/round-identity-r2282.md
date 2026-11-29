# QA 卡 — round_identity（r2282 bm-c）

- 面：`scripts/round_identity.py` → `results/round_identity.json` + `research/ROUND-IDENTITY.md`
- 触发：`Tools/s6_chain_bmc.py` 在命令行没给轮号时会回落到 `state-bm-c.json` 的 `round_no`：

  ```python
  with open("state-bm-c.json", encoding="utf-8") as f:
      round_no = str(json.load(f).get("round_no") or "0")
  ```

  而盘上 `state-bm-c.json round_no = 2275`、心跳同值、`round 系列 = 2281`（`**r2281` 报告头同值）。也就是说：**今天任何一个不带轮号的 `--all` 链跑，证据会被命名成 `_r2275bmc_s6_chain...`，落在真实轮号后 7 轮**。同一条漂移 r2271 报过、r2275 一次性 heal 过（2242→2275），六轮之后又回来了——这正是「会说谎的文件名」值得一面机检的理由。

## 本轮答案：`verdict = DAMAGE`

不是「台账落后」这件事被判红（contention 下落后的台账是**正确**行为：peer pid=52748 持有共享面，r2276–r2281 每轮都写了原因），而是**已经有 76 条落盘证据的文件名带着一个当时已被提交越过的轮号**。

```
round_identity: verdict=DAMAGE series=2281 state=2275 next=2282 mislabelled=76
```

### 逐条实证（可复核）

| 项 | 值 |
|---|---|
| commit 系列（bm-c 界定：subjects 点名本机 或 提交碰到本机三个面） | **2281** @ 2026-11-29T18:18:54，1,814 条 |
| round 报告头 `**rNNNN` | **2281**（2 处，主行 + tail 行） |
| `state-bm-c.json.round_no` | **2275**（lag −6） |
| 心跳 `round / round_no` | **2275 / 2275**（lag −6） |
| 心跳「当前任务」 | `r2240：竞争归属面…`（详细任务陈述停在 41 轮前） |
| 链自己的进度（`chain_start`） | **2227**（11-28 22:26） |
| 盘上链记录 | 814 条：ok 633 / **stale 76** / ahead 105 / undatable 0 |

stale 的判据是机械的：取文件自己的写入时刻（tracked 用 commit 时间，未 tracked 用 mtime），问系列「那一刻最新已提交的轮号是多少」，与文件名里的数字比。

最清楚的一条（本卡点名，可 `git log` 复核）：

- `results/_r2209bmc_s6_chain.json`，mtime **2026-11-28 12:26:44**，415 腿全链记录；
- `git log --since="2026-11-28 11:30" --until="2026-11-28 13:00"` → `3e07673978 2026-11-28T12:00:57 round 2213: a NAV's day comes from its own price path…`；
- 即写这条证据时本机已经提交到 round 2213，而记录自称 2209，**差 4 轮**。链记录体内没有 round 字段（`leg/rc/elapsed_sec/tail/timeout_sec` 五键），所以事后只能靠文件名认轮 —— 文件名错了，这段证据就永远说不清自己是哪一轮。

stale 的滞后分布：lag 1 = 31 条、2 = 18、3 = 8、4 = 6、5/6 各 1（合计 65 在 10-24 之后另有 11 条落在 10 月），最近一条 `_r2209`（11-28 12:26）。

## 写这一面时自己踩的三次（数字都留在面上）

判据不是一次写对的，三次错判都是同一根：**拿两个不同口径的东西比**。

| 版本 | 判红 | 错在哪 |
|---|---|---|
| 1 | 814 / 814 | 拿记录文件名与「写入时刻最新已提交轮号」等号比。但记录写在**自己那一轮提交之前**，正常记录天然 = 已提交轮号 + 1 |
| 2 | 539 / 814 | round 前缀在这棵树里是**三台机器共用的三个计数器**：bm-a 止于 1329、bm-b 止于 1276、bm-c 止于 2281。只按 subject 取系列＝三个计数器混洗 |
| 3 | 181（其中 ahead 105） | 只按 `round_reports-bm-c.md` 界定本机序列太窄：round 会用 `addendum/fix` 提交收口（如 r2137/r2140/r2143/r2147/r2148），这些提交不碰报告文件，系列看起来落后 12 轮 |
| 4（现行） | **76** | 界定 = subject 点名本机 **或** 提交碰到本机三面之一；只判「名字落后于已提交」；「名字超前」只印不判（无法与「从未落地的轮」区分） |

## 验证

- `--selftest` **14/14 PASS**：写入窗 `series_round_at` 两腿 / AGREE / 有原因滞后 / 无原因滞后 / 落后=damage / 轮在飞=ok / 自己那轮=ok / 超前不判 / 系列起点之前不可判 / 缺 state=UNKNOWN / 缺心跳=UNKNOWN / 两系列矛盾=CONTRADICTION / 渲染块点名全部来源 / 标记块非贪婪 / heal 资格 / **L15 诚实记录不得被误判（本条即版本 1 的病）**。
- `--check` **rc0**：重算 verdict / next_round / evidence_cutoff / mislabelled 四项与发布面逐项相等，并把页面标记块与「新鲜重渲染」逐字比对。
- **负控实弹（本窗）**：手工把页面里 `round_no | 2275` 改成 `2270` → `--check` 印 `FAILED page block does not match a fresh render (hand-edited?)` 且 **rc4**；重跑 `run` 后 **rc0**。
- `next` 子命令：`next round for bm-c: 2282 (last committed round 2281 at 2026-11-29T18:18:54)` + 两行显式调用模板。
- `heal` 未执行：`heal` 无 `--confirm` 只印 `would set … 2275 -> 2281`，且默认拒绝（state 与心跳是 peer 持有的共享面）。

## 未做 / 未验证（如实记）

- **未接链腿、未接冒烟腿**：本轮 `Tools/repo_write_contention.py` rc=3 CONTENTION（peer interactive pid=52748 仍在，17 个共享面为 peer 写），按 r1907/r1927 只做新增文件面，`Tools/s6_chain_bmc.py` 与 `smoke_test.py` 全程未改。
- **未 heal 台账**：`state-bm-c.json` 与 `fleet/machines/bm-c.json` 都是 peer 持有面，本轮只测量不改写；`heal --confirm` 是非让路窗的一条命令。
- **未清理 76 条历史记录**：只测量不删（treasure 律：证据面不改写）。
- stale 的**成因**只到「用了旧轮号」这一层；是 state 回落、还是宿主自己心里算的轮号，本面不判（记录体内没有 round 字段，无法归因）。
- `ahead` 105 条未判：可能是「轮在飞」「从未落地的轮」或「跨宿主并行」，三者本面无法区分。
