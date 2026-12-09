# QA — smoke reds vs the running chain (r2648, bm-c)

**问题**：09:15 的全量冒烟报 5 条红，全部是「已发布面 vs 重派生」类。上一轮的链（round 2647，513 腿）此刻还在跑。下一轮到底该等还是该修？

**本轮交付**：`Tools/smoke_red_chain_eta.py`（selftest **18/18 PASS**）+ 证据面
`results/smoke_red_chain_eta.bm-c.json`，判词 **ALL_WAITING_ON_CHAIN**。

## 五条红的写手位置（取自链自己的 LEGS 表 + progress.jsonl，非估算）

| 冒烟红（面） | 写手腿 | 链内序位 | 本轮实测状态 |
|---|---|---|---|
| CEO one-pager（战报§九跨面一致） | `daily_report` / `etf_book_ceo_page` | @302 / @238 | 未到（ETA ≈ 18/3 min） |
| data lane freshness board | `data_lane_freshness_close` / `data_lane_freshness` | @292 / @11 | 首跑@11 已完成（08:24:29），收口重跑未到（ETA ≈ 16 min） |
| capital_union_decision（union/carry_book drifted） | `capital_union_decision` | @229 | 未到（ETA ≈ 1.4 min） |
| book_mix_resid_placebo（1.240447 vs 1.240968） | `book_mix_resid_placebo` | @492 | 未到（ETA ≈ 61 min） |
| etf_book_brake_sensitivity（upstream receipts moved） | `etf_book_brake_sensitivity` | @499 | 未到（ETA ≈ 62 min） |

链实测：round 2647，done=223/513，最近腿 09:3x 仍在推进（`running=True`）。

## 为什么这五条是「等」而不是「修」

1. **时序算术**：今日战报 `REPORT-2026-12-09.md` 生成于 **05:45**（§九 四面同为 2026-12-07），
   而 zt/heat 面板在 **08:28** 才由链的 `update_zt_pool`(@33)/`update_heat`(@34) 推进到 12-08。
   风险带现在读 12-08 → 战报与风险带必然不一致，`daily_report`(@302) 重跑后同一批数据会重新对齐。
2. **板先于料**：`data_lane_freshness`(@11) 在 **08:24:29** 跑完，**早于** 08:28 的两条数据腿 →
   板上 heat/zt「behind_1d」按构造是旧读数；链尾 `data_lane_freshness_close`(@292) 会重算。
3. **三条 ETF 书面的 check 腿自带重发布半边**（check→run），链跑到即自愈。

## 复问方式

```
python Tools\smoke_red_chain_eta.py run     # 重算位置面（ETA 会随链推进更新）
python Tools\smoke_red_chain_eta.py check   # 面比输入旧 -> STALE（rc0，交链自愈）
python Tools\smoke_red_chain_eta.py selftest
```

`check` 契约（r2475）：链推进/冒烟改写 → 打 `STALE:` 行 rc0；只有面自相矛盾（WAITING 行没有 pending 写手、
SURVIVED 行还有 pending 写手、主机不符）才 `CHECK FAILED` rc1。

## 诚实边界

- ETA 是「剩余腿数 × 最近 60 腿均值」，长腿会让它漂；面里带 `mean_sec` 与 `last_ts` 可复核。
- 位置只证明「写手还没轮到」，**不证明**写手跑完一定翻绿：三条 `capital_union/placebo/brake` 的重发布是否成功
  要等链跑到再看（链自己的 rc 与新一轮冒烟为准）。
- 本轮**没有改任何共享面**、**没有重跑 S6 链**、**没有重跑全量冒烟**（竞争探针 rc3，沿用 r1927 新增文件面专项）。
- `SURVIVED_WRITER`（写手跑在冒烟之前而红仍在）才是缺陷信号；本面今天为 0。
