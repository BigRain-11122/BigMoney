# r2848 · 29 条「永不说 STALE」的腿，按谁真的在读它的面定价

**问题**：r2847 留下 29 条候选腿（check 永远印不出链付钱的那个 stale 词）。上一轮把它们当**一个**缺陷排队。
本轮问的是另一个问题：**这 29 条里，哪几条真的可能把过期数字递给读者？**

**产出**（新增文件面，未改任何共享面——本轮 `repo_write_contention` rc3，两个交互宿主在动共享面）：

- `scripts/chain_contract_candidate_triage.py`（自检 **14/14**）
- `results/chain_contract_candidate_triage.json`（`TRIAGE_LADDER_READY` · fp `23a165d232ebc31e`）
- 本卡

## 一台腿不是一种缺陷，是三种

| 类 | 判据（两个独立事实同时成立） | 本轮条数 | 危害 |
|---|---|---|---|
| `SILENT_STALE_RISK` | 写出一个 results 面 **且** 有代码真的读这个面 | **16** | 链永远付不了刷新 → 读者拿到的是**上一次手工跑**留下的数字 |
| `FACE_NO_READER` | 写面但无读者（r1108 有产无读） | **13** | 下游不可能见过期数 → 修复方向是退役不是补 stale 分支 |
| `NO_FACE` | 没有可确认的输出面（check 只打印） | **0** | 没有陈旧面可言，成本只是静默的那一趟 |

排序=类（silent stale > 死面 > 无面）→ 每趟 check 实测秒数降序。**秒数不是危害**：一条 check 永不说 stale ⇒ 永远 rc0 ⇒ 链从不刷新它，秒数只是「每趟静默通过要花多少」。

## 读数

- 29 条候选：**16 silent stale / 13 死面 / 0 无面**；一趟全部跑过 **24.4s**（其中 silent 子集 10.3s、死面子集 14.1s）——秒数取自 r2846 深扫面（19:57 快照）。
- 面来源：**29/29 由命名约定解析**（`results/<leg>.json` 或 `results/etf_book_<leg>.json`），生产者自述扫描（6003 个顶层面）在本树上是 0 用——已改成惰性，`run` 全程 **2.97s**（含启动与代码索引）。
- **直接喂 CEO 页的两条**：`etf_book_seat_mde`（读者 4 家，含 `etf_book_ceo_page.py`）、`etf_book_width_neighbors`（读者 `etf_book_ceo_page.py`）→ 这两条是修复第一顺位，不是秒数第一的那条。
- 读得最广的一条：`sibling_entry`（5 家读者：alias census/stability、sibling_gap、swap_freshness、label_census）。
- 排第一的 `etf_book_capacity_ruler_matrix`（1.1s）读者是 `etf_book_capacity_production_fills.py`——而它自己也是候选（第 3 位），两者互为上下游，属「谁先修谁」的环，登记在此不猜。

## 负控（跑出来的，不是声称的）

- 面缺失 → `STALE face missing` **rc3**；fresh 面 → `CHECK_OK` **rc0**；指纹被改 → `STALE inputs moved` **rc3**（自检 L12–L14，现场真跑 `check()`）。
- 未知子命令 → **rc2**（L15，r2782：位置参数里的词不能只是装饰）。
- 读者排除是活的：首版把 `reader_text_audit.py` 当读者，`etf_book_rank_ladder_width` 被判 `SILENT_STALE_RISK`；把「只为核对外观而读面」的五类件（smoke/文本审计/json 面守卫/卡片卫生/宝藏守卫）移出读者集后，它当场降为 `FACE_NO_READER`，silent 由 **17→16**。同一份数据、两把尺子，这正是本工具要区分的东西。

## 它不说什么（如实）

1. 读者判定=**文本提及**，不是数据流证明：一个脚本提到面名未必真的读它；反向，一个面被 `glob` 扫到也不会被记进读者集。
2. `secs` 是 r2846 深扫的**快照**，上游脚本一改就旧；`check` 会把这一点喊出来（脚本 digest 变 → STALE）。
3. **没有接进链**：`Tools/s6_chain_bmc.py` 是共享面，本轮竞争态下不碰，接线留下轮。
4. 13 条死面里 0 条被判定为「可以立刻退役」——退役要过 `treasure_guard prescan`，且其中有面可能被研究卡引用（本轮只扫代码读者，未扫 `research/`）。

## 复跑

```
python scripts/chain_contract_candidate_triage.py selftest   # 14/14
python scripts/chain_contract_candidate_triage.py run        # 2.97s
python scripts/chain_contract_candidate_triage.py check      # CHECK_OK rc0 / STALE rc3
```
