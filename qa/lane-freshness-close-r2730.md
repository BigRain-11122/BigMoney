# QA — 数据供给面追平 2026-12-10（r2730）

**面** `data_lane_freshness` · **参照日** 2026-12-10 · **判词** `ALL_LANES_FRESH`（15 in_sync / 0 behind / 1 retired）

| # | 检查 | 证据 | 状态 |
|---|---|---|---|
| 1 | 开工前确认本机是 bm-c | `fleet/machine.json` = bm-c；本轮所有写入面按 bm-c 命名 | PASS |
| 2 | 同宿主竞争探针 | `Tools/repo_write_contention.py --lookback-min 45` = rc0 PEER_IDLE_ALIVE（2 个 interactive 宿主 idle、repo_writers=0） | PASS |
| 3 | 孤儿面收编 | `Tools/orphan_face_probe.py kill`：pid 26104（`python ... scripts/update...`，父 DEAD、CPU 停滞、无隐藏宿主祖先）已击杀；在飞 S6 链 pid 31880 判 working 未动 | PASS |
| 4 | LHB 接管有授权 | `update_lhb.py --takeover` 打印 owner bm-a silent 533.9h ≥ 120min；authority 记 `took_over_by=bm-c` | PASS |
| 5 | LHB 补数真实到盘 | `updated: +75 rows, cutoff 2026-12-09 -> 2026-12-10, total 269,993`（14s）；status `cutoff=2026-12-10` | PASS |
| 6 | LHB 无重复/无错日 | 采集器内建 overlap 逐行校验（本轮无 mismatch）；cutoff 由面板字节 derive | PASS |
| 7 | THS 面板 12-10 在盘 | `data/ths_ggzjl/daily/2026-12-10.csv` 428,744B（12-11 01:22 落盘）；`status.json` cutoff=2026-12-10 / complete=true / rows=5,222 | PASS |
| 8 | THS gate 幂等 | `python scripts/update_ths_panel.py` → `no-op: daily 2026-12-10.csv already collected`；零网络 | PASS |
| 9 | 车道板重跑后全绿 | `python scripts/data_lane_freshness.py` → `verdict=all_fresh counts={'retired': 1, 'in_sync': 15} worst=None` | PASS |
| 10 | 车道板不是自说自话：每条 tail 逐 lane 印出 | 输出 15 行 `in_sync tail=2026-12-10 missing=0`（含 ths_panel / lhb_inst / heat / zt_pool / repo / marks / futures / astock_daily…） | PASS |
| 11 | 接管透明度保留 | 板面仍印 SILENT-OWNER bm-a (533.92h) / bm-b (997.08h) 与 taken_over 映射，未把接管写成「本来就是 bm-c 的」 | PASS |
| 12 | CEO 一页纸 ⓪b 同源 | 重跑 `scripts/ceo_live_usage.py` 后 ⓪b 读「15 条追平 / 0 条今日待采 / 0 条落后 1 天 / 0 条停滞 / 1 条已退役，参照日 2026-12-10」 | PASS |
| 13 | 页面日期与新读数同源 | LIVE-2026-12-11.md 生成时刻 2026-12-11 01:48，读数 as_of 同一窗 | PASS |
| 14 | attrition 账本守卫 | `scripts/attrition_ledger_guard.py scan` → CLEAN (no active loss)，4 文件；历史 shrink 已 healed 注记 | PASS |
| 15 | 本机账本类型自证 | 心跳 `heartbeat_epoch_utc`=int、`clock_read`=ISO 含 T（2026-12-11T01:52:05+08:00）；state round_no=2730 | PASS |
| 16 | 未起第二条 S6 链 | 在飞链 r2722（pid 31880，406/540 腿）判 working；本轮采信其已跑腿，不重跑、不写其面 | PASS |
| 17 | 不碰 bm-a 专属单写面 | `monitor.build_status` / `daily_scorecard` / `strategy_scorecard` 未在 bm-c 写（r378 单机守卫）；dashboard 窗口红如实留待 bm-a | PASS |

**读数**

- 车道板：`in_sync=15 / behind_1d=0 / retired=1`，参照日 **2026-12-10**（此前 13/2）
- LHB：cutoff **2026-12-09 → 2026-12-10**，+75 行，总 **269,993** 行
- THS：`daily/2026-12-10.csv` **428,744B / 5,222 行**
- CEO 页 ⓪b：「全部 16 条数据车道都追平参照日」

**这一面不能回答什么**

「追平」= 每条车道到它自己声明的尾日，不是「每条车道的数据都完整」。
新增的 12-10 行只补当天横截面，不补任何历史缺口（例如 moneyflow 11-20→12-04 的十日空洞仍在，
源恢复后需显式 gap-fill，见 `results/moneyflow_endpoint_matrix.json`）。

**未做与原因**

- 全量冒烟未重跑：`smoke_reuse_probe` 判 `SMOKE_FINISHED`（r2725 摘要，916 腿 836 过）按律采信；
  该摘要 23:57 生成时 stale 族正被在飞链治理，本轮复核的几条（CEO 页 490→494 PASS、ticket-days/card-days AGREE）
  均已自愈，待链收尾后一次性复核更省。
- `dashboard_status` 窗口读数落后（moneyflow 8/sina_mf 10 vs board 7/9）是 bm-a 单写面，bm-c 不可写。

## 追加：帽子轴的第二层（同窗治愈）

车道板全绿之后，CEO 页 ② 仍写「这顶帽子按 2026-12-10 的时钟铸出，但 heat@2026-12-09 落后一天」。
查因果链：`market_clock_call`（22:12）在链里排在 `update_heat`（22:26）之前，于是 clock face 把
`heat_stale=true / heat_asof=2026-12-09` 记死；cap 面按设计如实印 `CAP_MINTED_ON_STALE_AXIS`，页面照抄。
heat 22:26 已追到 12-10 —— 页面读的是两个上游之间 14 分钟的时序缝。

| # | 检查 | 证据 | 状态 |
|---|---|---|---|
| 18 | heat 面板真值 | `results/heat_update_status.json`：`latest_snapshot=2026-12-10`、`verdict=snapshot 2026-12-10 landed`、12 份快照 | PASS |
| 19 | 时钟面重铸 | `market_clock_call.py run` → `CALL-2026-12-10.md` cell=RED_COOL；`call_latest.json` 的 `heat_stale` 转 false | PASS |
| 20 | cap 面重铸 | `regime_cap_vs_book.py` → `clock_axis.verdict=AXES_ON_ONE_DAY`，`heat_asof=2026-12-10`，`stale_axes=[]` | PASS |
| 21 | 页面句子随之变对（不是改措辞） | LIVE-2026-12-11 重跑后 `'落后一天' in text` = **False**；句子消失由数据驱动 | PASS |
| 22 | 单写守卫未被绕过 | 重跑时 `lane_io single-writer guard: l3_activation_table host=bm-a -> skip`（该面按规矩跳过） | PASS |

**教训（已入 CODELY.md r2730 条）**：上游晚到一步，下游会把这一秒印成永久缺陷；修它是重排/重铸，不是改句子。
