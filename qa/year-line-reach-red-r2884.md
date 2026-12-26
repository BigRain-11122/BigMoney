# QA · year_line_reach 两条新红：旧父面被读成控制臂不对 + check 在 refusal 形态上炸 KeyError（r2884）

- machine: `bm-c` · round 2884 · dept 数据/工程
- files: `scripts/etf_book_year_line_reach_red_probe.py`（selftest 18/18）· `results/etf_book_year_line_reach_red_probe.json` · `research/ETF_BOOK_YEAR_LINE_REACH_RED.md` · `qa/year-line-reach-red-r2884.md`
- 上游：check-only 清扫 2026-12-26T22:40:59 `results/chain_contract_checkonly_audit.json`（226/262 probed，INCOMPLETE_SWEEP，11 red）新露出的两条红
- 本轮约束：`repo_write_contention` rc3 **CONTENTION**（interactive host pid 5828 在位 + 本机 S6 链 2876 切片 j 仍在写共享面）→ 只落**新文件面**，不改共享面、不重跑链

## 红项（清扫原文）

| 腿 | rc | first_line |
|---|---|---|
| `year_line_reach_write` | 2 | `[cell] N3_R10_10bp cagr=11.1 top2=0.675561` |
| `year_line_reach` | 1 | `Traceback (most recent call last):` |

两条都记成 `UNEXPLAINED_RED`。

## 根因一（rc=2）：上游旧了 10.9 分钟，被读成控制臂不对

`scripts/etf_book_year_line_reach.py` 的 `run()` 在自己重建控制臂之后，拿它去比
`results/etf_book_year_gate/YEAR-GATE.json` 里 published 的 `nobond_vt08_adopted`
那本书：

- run 写在 22:36:29 的 refusal 面：`control` = **cagr 11.35% / top2 0.708256**；它读到的
  published = **cagr 11.39% / top2 0.7081**（那是 12-20 18:37 那份 gate 面，cutoff 12-18）
- 差：share **1.56e-4** > 该脚本自己的 `TOL_TOP2 = 5e-5` → `REFUSED_CONTROL_MISMATCH`；
  cagr 差 0.04pp ≤ `TOL_CAGR_PP = 0.05`（没超）
- 22:47:25（**656 秒后**）链腿 `year_gate_write` 把 gate 面刷到 cutoff 2026-12-25：
  published = **cagr 11.35% / top2 0.7083**
- 拿同一个控制臂比今天的 gate：share 差 **4.4e-5** ≤ 5e-5（余量 6e-6）、cagr 差 **0.0** → **复现**

所以 rc=2 不是「控制臂/书变了」，是「父面比我手里的面板旧」。写得出的证据：
（1）refusal 面存的那对 published 与今天 gate 的 published 不是同一对；
（2）gate 的 asof 比 refusal 的 asof 晚 656s；
（3）同一个 control 对今天 gate 落在容差内。
（注：`TOL_TOP2 = 5e-5` 恰好是 gate 面把 `top2_share` 印到 4 位小数的舍入半步长 0.00005。）

注意 refusal 分支把面**覆盖**成了精简形态（`face/asof/verdict/published/control/cells/elapsed_sec`），
不再带 `checks_frozen` / `evidence_cutoff` / `source_face`，也就是把上一版 accepted 面（12-11）
压掉了。

## 根因二（rc=1 Traceback）：`check()` 无条件读 refusal 面没有的键

`scripts/etf_book_year_line_reach.py` 第 555 行：

```python
c["top2_share"] <= d["checks_frozen"]["top2_share_max"]
```

refusal 形态没有 `checks_frozen` → `KeyError: 'checks_frozen'`，整条 check 以 Traceback 结束。
（`check()` 的两处新鲜度门也一并静默跳过：`d.get("evidence_cutoff")`、`d.get("source_face", {}).get("asof")`
在 refusal 面上都是 None。）

## 实测数字（探针从盘上两件面重算，未重建面板）

| 项 | 值 |
|---|---|
| 控制臂（refusal 面 `control`） | top2 0.708256 · cagr 11.35% |
| refusal 读到的 published | top2 0.7081 · cagr 11.39% |
| 今天 gate（asof 22:47:25，cutoff 2026-12-25） | top2 0.7083 · cagr 11.35% |
| 差（refusal 口径） | share 1.56e-4（超 5e-5）· cagr 0.04pp（未超） |
| 差（今天 gate 口径） | share 4.4e-5（未超）· cagr 0.0 |
| gate 比 refusal 晚 | 656.0 s |
| 拿原脚本自己的 `check()` 跑这面 | `KeyError: 'checks_frozen'` |

按今天冻结规则从 refusal 面存的 12 格算出来的**下一次 run 的判词**（预计，不是实跑）：
`passing=[]`，`shape-ok-capacity-fail=[N3_R10_10bp, N5_R10_10bp]` → **REACHED_IN_SHAPE_NOT_IN_CAPACITY**；
最佳格 `N5_R10_10bp`（top2 0.656306，cagr 12.65%）。

容量（gate 的 C1 地板 20,000,000）：12 格全部不过；最大格 14,199,511（地板的 71.0%）；
两个过形状的格 `N3_R10_10bp` 6,283,047（31.4%）、`N5_R10_10bp` 10,471,745（52.4%）。
对比 12-11 的 accepted 面（cutoff 2026-12-10）：`N3_R10_10bp` 14,067,921 → 6,283,047（**−55.3%**）、
`N5_R10_10bp` 12,357,242 → 10,471,745（−15.3%）——**判词没换，数掉了一半**（换的是 12-25 末 bar 的 live picks）。

缺口形状（控制臂年收益，70.00% 线）：2025 让回 **2.2556pp**（43.0627→40.8071）或
2026 再涨 **0.9667pp**（0.9914→1.9581），两条最大年才落回线。

## 修法（本轮不动共享面，留给 clean window）

1. `run()` 比控制臂**之前**先比截止日：`src["data"]["last"]` 与自己面板末 bar 不等 →
   `print("STALE: source face is priced on %s, my panel ends %s")` 并 `return 3`，**不写面**
   （不要把 accepted 面覆盖成 refusal）。
2. `check()` 开头挡 refusal 形态：`if d.get("verdict") == "REFUSED_CONTROL_MISMATCH": print(...); return 1`
   （或再读 gate 的 `gate_rules` 顶替 `checks_frozen`）→ 不再 KeyError。
3. 附带（清扫侧，r2883 已记）：check-only 清扫对 `check_cmd` 是 `run` 的写腿照跑 → 它不
   只读、还会覆盖面；这一条就是「清扫把面写坏」的第二例。清扫应跳过 run 腿或先判 digest。

## 验证（本轮实跑）

- `python scripts\etf_book_year_line_reach_red_probe.py --selftest` → `selftest: 18/18 PASS` rc0
- `... run` → rc0：`verdict=STALE_PARENT_READ_AS_CONTROL_MISMATCH`，
  `flags={CHECK_CRASHES_ON_REFUSED_SHAPE:true, REFUSAL_OMITS_FROZEN_CHECKS:true,
  PARENT_MOVED_AFTER_REFUSAL:true, NEXT_VERDICT_FROM_CELLS:REACHED_IN_SHAPE_NOT_IN_CAPACITY}`，
  `d_top2_refusal=1.56e-4`、`d_top2_now=4.4e-5`
- `... check` → `CHECK OK: verdict=STALE_PARENT_READ_AS_CONTROL_MISMATCH d_top2_now=4.4e-05
  next=REACHED_IN_SHAPE_NOT_IN_CAPACITY crashed=True` rc0（check 会重跑被探脚本自己的
  `check()` 现场复验崩溃，且核对两件输入面 asof 未动、所有数字从面内字段重推）

## 未验证 / 未做（如实）

- 未改 `scripts/etf_book_year_line_reach.py`、未重跑 `year_line_reach.py run`、未更新
  `results/etf_book_year_line_reach.json` / `research/ETF_BOOK_YEAR_LINE_REACH.md`（CONTENTION 只落新文件）。
- 22:36 那一版旧 gate 面（11.39/0.7081）已被 22:47 刷新覆盖，盘上无副本；「父面旧」是由
  「refusal 存的 published ≠ 今天 gate」+「gate asof 晚 656s」推出来的，不是直接读到旧文件。
- 下一次 run 的判词 `REACHED_IN_SHAPE_NOT_IN_CAPACITY` 与两格容量是从 refusal 面存的 12 格
  按今天规则算的**预计**，不是本轮实跑值。
- `year_line_reach` 探针面未注册为 S6 链腿/冒烟腿（CONTENTION 禁碰共享链表），下个 clean window 补。
- 其余 10 条 check-only 红未动；其余工作树遗留脏件未暂存未提交。
