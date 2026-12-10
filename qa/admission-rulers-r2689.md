# QA · 准入尺子 vs 年轴并排面（r2689）

对象：`scripts/etf_book_admission_rulers.py` · `results/etf_book_admission_rulers.json` · `research/ETF_BOOK_ADMISSION_RULERS.md`

## 判据与证据

| 项 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 自检 | 全腿过 | `python scripts/etf_book_admission_rulers.py selftest` → `SELFTEST PASS 16/16` | PASS |
| 主运行 | 产物落盘 + 判词 | `run` rc0 93s → `verdict THE_RULERS_SPLIT_THE_GRID` / `axes THE_TWO_AXES_DISAGREE_ON_SOME_CELLS` / `tape TODAYS_TAPE_IS_TYPICAL_OR_BETTER_ON_EVERY_CELL` / `k1 K1_NEVER_BINDS_ON_THIS_TAPE_HISTORY` | PASS |
| 自一致性 | 每格 axes 能由两判词重算；三条词面能由 cells 重读；K1 算术能由 need 重算 | `check` → `CHECK OK cells=16 ...`（rc0） | PASS |
| 复现门 | 16 格逐格对齐 r2687：cagr ≤0.5% / aum ≤2% / 年轴判词逐格相等，同 cutoff | `repro.status=PASSED`；cutoff 两侧同为 `2026-12-09` | PASS |
| 零新阈值 | 三条否决线、地板、K1 镜头全部 import；年轴 import；引擎两条路径 import | 头注四节 + 代码 import 清单；check 复核三常量（`GATE_OOS_SHARPE_MIN`/`GATE_CAGR_MIN_PCT`/`GATE_IMPACT_MAX`）未动 | PASS |
| 冻结先于读数 | 九种词面（4 axes + 4 grid + tape + k1_binds）在模块头注写死；`check` 只重算不加新词 | 头注 VERDICT RULES 节 | PASS |
| 禁未来数据 | K1 历史用滚动 20 bar 中位（as-of）；自检 L7 用未来尖峰证明前 7 个调仓日逐字节不变 | `selftest L7`；`adv20_panel` 实现 | PASS |
| 口径披露 | 今日磁带与历史诊断分开印；`tape_bar` 逐格；10M 档只披露不否决 | 面内 `k1_recipe` / `honest` 四条 / 每格 `tape.tape_bar` | PASS |
| 证据切点 | 顶层 `evidence_cutoff` 且与输入冻结同刻 | `2026-12-09`；`repro.cutoff_this_run` 同值 | PASS |
| 零写共享面 | 本轮只新增文件面；未改任何既有脚本/账本；未重跑 S6 链 | `git status` 面 = 新 3 件 + 报告/state/心跳 | PASS |
| 记账预算 | 轮报告 1 + state 1 + 心跳 1 = 3 处（≤5） | 见轮报告 | PASS |

## 自捕（本轮修掉的自身缺陷）

1. **repro 门抓住单位混用**：初版把百分数 cagr 与 r2687 的小数 cagr 直接相除，16 格全报 `cagr_rel_drift=99.0`。不是数据漂移，是「两把尺子单位不同」。修正 `cagr_pct/100` 后 16/16 PASSED。**这条正是 repro 门存在的理由：它先咬住了写门的人。**
2. **check 抓到整数取整造成的假红**：`k1_need_cny` 初版 round 到整数元 → N30/N35（3,333,333.33 / 2,857,142.86）与精确值差 0.33/0.14 元，check 判 `k1_need drift`。一条永远说不对的红会让链永远治不好它（r1850 族）；修正为 4 位小数 + 1e-3 容差。
3. **selftest 两处算术笔误自捉**：L4 的 need 手算 5M（真值 50M）、L13 的合成磁带 6e6（过不了 1M 档），自检当场判负两次后改正。

## 未做（诚实）

- 未测 1% ADV 口径的承载（r2687 未验证项③继承）；未测冲击/点差/开盘深度。
- K1 历史是「今日书 × 历史磁带」的磁带质量诊断，不是历史书回测；不宣称 K1 在过去任何一天会通过某本历史书。
- 未把新腿接进 S6 链 / 未接冒烟腿（本轮为产品轮；444 链 168/514 停在中途，CONTENTION 状态下禁碰共享面）。
- `floor_and_admission` 是读数列表，不改生产配置、不改注册件、不给资本主张。
- 整张 889 腿冒烟沿用 2026-12-10T01:56 转录，未重跑。
