# r2402 · CEO 页补齐「空仓那半天值多少钱」＋四条新链腿落地

日期 2026-12-03 00:2x–01:0x ｜ 机 bm-c ｜ 归属 dept: 工程/研究（页面读出面）

## 1. 本轮回答的问题

上一轮（r2401）算出「择时书里空仓的那一半按 GC001 计息值 0.78–1.34pp/年」，
但它只活在自己的面里（`results/basis_timing_cash/CASH.json`），CEO 页里
⑦ 指数期货 carry 书的**每一个数字都按空仓零利息**印——读者拿到的收益是低估的，
而「利息会不会推翻判词」这件事页面上一个字都没有。

同一时间窗里，r2397/r2399/r2400/r2401 四张已发布面（basket/control/frames/cash）
**一条链腿都没有**——r1282 的孤儿面族：面会漂移，只有人打开页面才会发现。

## 2. 做了什么（两件实物）

### 2.1 四条链腿（r2402，来自本窗开工时盘上的未提交改动，本窗实跑验收）

`Tools/s6_chain_bmc.py` 尾部新增 4 腿，每腿 `check`/`run` 对：

| 腿 | check | run |
|---|---|---|
| basis_timing_basket | `scripts/basis_timing_basket.py check` | `run` |
| basis_timing_control | `scripts/basis_timing_control.py check` | `run` |
| basis_timing_frames | `scripts/basis_timing_frames.py check` | `run` |
| basis_timing_cash | `scripts/paper_basis_timing_cash.py check` | `run` |

实跑（本窗，非转述）：

```
$ python Tools\s6_chain_bmc.py --only=basis_timing_basket,basis_timing_control,basis_timing_frames,basis_timing_cash 2402
0 basis_timing_basket     1.1s {"ok": true, "evidence_cutoff": "2026-12-02", "verdict": "BASKET_THIN"}
  0 basis_timing_control     1.7s CHECK OK: 4 product(s) reproduce; page block matches
  0 basis_timing_frames     1.0s CHECK OK: 2 product(s), frames and bridge reproduce, page block byte-equal
  0 basis_timing_cash      4.4s OK: 4 products, cutoff 2026-12-02, verdict CASH_LEG_MOVES_THE_VERDICT
chain: 4/4 rc0 -> results/_r2402bmc_s6_chain.only-basis_timing_basket-basis_timing_cash+4-2e855115.json
```

四条面 `evidence_cutoff` 一致为 2026-12-02（当日最后一根完整 bar），没有一条被链腿
判 STALE，所以本轮链腿是**只验证、不重建**。

### 2.2 CEO 页 ⑦ 新增「空仓那半天」块

`scripts/ceo_live_usage.py`：新增 `_carry_cash_leg_face()`（只读面、逐字段搬运，
不在这里重算），payload 键 `carry_cash_leg`，渲染在「带内不等于这本书会买」之后、
保证金块之前（利息改变的是「择时是否强于同样平均仓位」这个判词，先读准入再读钱）。

今日页（`docs/live_usage/LIVE-2026-12-03.md` 第 296–301 行）实际印出：

```
- **空仓那半天不是白放着**：按 GC001 (1-day exchange repo) 隔夜计息（每次停泊 0.10 bp 费用），这段利息值 **+0.78~+1.34pp/年**（IF +1.34／IC +1.31／IH +1.32／IM +0.78）
  - **但四条腿抬得几乎一样**：持同样平均仓位的对照臂自己也拿到 +0.75~+1.14pp，抬升差最大只有 **+0.20pp**
    —— **利息是钱，不是本事**：上面「择时是否强于同样平均仓位」的判词基本不动，因为两边同时收到同样的利息
  - 唯一翻面的是 IH p 0.160→0.056（NOT_DISTINGUISHABLE_FROM_SHIFTED_WEIGHTS→TIMING_ALIGNED）·面里自标 borderline —— 读作**判线移动**，不是「补上利息它就成立了」；零分布整体重新计息，所以 p 会跟着动
  - 诚实一条：未计税、滑点与银期转账摩擦（按日无缝转移假设），所以这是**上界**
  - 出处：`results/basis_timing_cash/CASH.json`｜generated 2026-12-02T23:14:05+08:00｜cutoff 2026-12-02
```

三条守则落在这段里：

1. **钱与排名分开印**（r1234/r2157 族）——+1.34pp 不是技巧，对照臂也拿了 1.13pp，
   真正回答「择时有没有用」的是抬升差 ≤0.20pp；
2. **不印没有出处的数**——第一版写了「零分布宽度约 2pp/年」（这是 r2401 QA 里的口述），
   面里没有这个字段，本轮已删，只留机制句「零分布整体重新计息，所以 p 会跟着动」；
3. **缺面不冒充**（r98）——面缺失时印「现金腿面未产出（缺面不读 0）」并明确
   「上面的收益一律按空仓零利息算」，不给出任何一个利率数字。

## 3. 自检与负控

`python scripts\ceo_live_usage.py selftest`：**ALL PASS**，其中新增 3 腿：

```
[PASS] the carry section prices the idle half at the repo rate (r2402)
[PASS] the cash block keeps the money apart from the ranking (r2402)
[PASS] a missing cash face prints no rate and says why (r2402)
```

- 第二条腿同时检查 `largest_asymmetry_pp` 以 `+0.20pp` 的形式出现在页面上——
  手改该字段即红（对应面在盘上，改一个数就能触发）；
- 第三条腿是缺面负控：把 payload 里的 `carry_cash_leg` 置 `present: False`，
  断言页面**出现**「现金腿面未产出」且**不出现**「空仓那半天不是白放着」。

`python Tools\page_repeat_guard.py scan` → `4 face(s) scanned, 0 repeated sentence(s)`
（r1911：同一张面在页上出现两处出处会被读成两条证据；本块出处句与上段不同面，未触发）。

## 4. 没做的（如实）

- 全量冒烟本窗在跑（`_r2402_smoke.out`），收官数字以轮报告为准；本 QA 只覆盖本条改动；
- 本块**没有**接进 answer book（⑬ 一页纸问答）：问答里「四个品种都不在带内」那行
  仍按零利息口径，下一步应在 answer book 的 carry 行补一句现金腿；
- 现金腿本身的口径边界（上界、日间无缝转移、GC001 停泊费 0.1bp）没有被本轮改动，
  它们是 r2401 面的性质，页面已照抄。
