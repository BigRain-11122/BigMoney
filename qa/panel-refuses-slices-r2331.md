# QA — 面板边界开始拒收冻结切片（r2331, bm-c）

## 被修的东西

`scripts/etf_composite_pf.py::_dedupe()` 以前以**文件 stem** 为面板键。`data/daily/510880_t73.csv`
是 T-73 的历史切片（2007-01-18..2026-09-22，与 `sh510880` 逐日同价），于是它以自己的名字
进入了横截面，和它的活码孪生并排出现：

- r2329 量出上界：`510880_t73` 过 `min_hist>=120` + `20d 额>=20M` 双闸共 **2850 个 session**；
- r2330 把它换成价格：同一引擎下 A（原样 1648 键）9.28% vs B（去掉非活码 1647 键）8.93%，
  **gap +0.35pp 年化**，全部落在 IS 半段；2021-08-25 那天五个席位里有两席押同一只 ETF。

即"回测里有一部分收益来自同一只 ETF 被数了两遍"，不是行情，是记账。

## 修法（最小、显式、可读）

在面板边界拒收非活码，而不是改 `_stem_key` 的语义——审计工具仍在用 `_stem_key` 命名这类文件。

```python
LIVE_STEM = re.compile(r"^(?:sh|sz)?\d{6}$")
REFUSED_MEMBERS = []
```

`_dedupe()` 遇到不匹配的 stem 就记入 `REFUSED_MEMBERS` 并跳过。**拒收被记录下来**
（r1243：一个读不到的拒收和一份干净文件长得一模一样），并由主书面自证：

```
results/etf_nobond_vt.json -> "refused_members": ["510880_t73"]
```

## 验证

| 项 | 结果 |
|---|---|
| `python scripts/etf_composite_pf.py --selftest` | **PASS 4/4**（新腿 4：拒收 `510880_t73` 且保留 `510880`——「全拒」不能过这条腿） |
| `python scripts/etf_nobond_vt.py run` | rc0（57s，cutoff 2026-11-30，`universe=1538`，`refused=['510880_t73']`） |
| `python scripts/etf_nobond_vt.py check` | rc0 `3 arms, production nobond_vt08 penalty 1.02pp, sign_stable=True` |
| 链腿 5 条（`--only`） | **5/5 rc0**：etf_book_production / etf_book_order（TICKET-2026-11-30 生成）/ k_grid / etf_nobond_vt / etf_nobond_ticket（TRADABLE_AT_1M, scale 0.8592） |
| 消费面 check | `etf_book_do_or_wait` 13/13 · `etf_book_width_fit` CHECK_OK · `etf_book_ticket_floor` TRADABLE_AT_1000000 · `etf_book_ceo_page check-ticket-days` AGREE |

## 修复后的读数（cutoff 2026-11-30）

| 臂 | 年化 | 波动 | 夏普 | 最大回撤 | 最差年 | 负年 | OOS |
|---|---|---|---|---|---|---|---|
| nobond_base | 15.70% | 16.38% | 1.010 | -15.77% | +2.33% | 0 | 22.34% |
| **nobond_vt08（生产候选）** | **11.37%** | 10.50% | **1.121** | **-10.21%** | +0.38% | 0 | 18.98% |
| nobond_vt12 | 13.26% | 13.88% | 1.004 | -14.72% | +0.84% | 0 | 22.33% |

（这两组数字同时含两个变化：面板去掉假成员、数据推进到 2026-11-30。要单看修复的价，
用 r2330 的同数据对照：+0.35pp。）

## 诚实边界

- **190 个 `import etf_composite_pf` 的脚本没有逐一重 derive**。本轮只收敛了链上的五条腿。
  各面若自带 parity 腿（例如 `etf_book_cap_policy_arms.check` 会重算 r2258 两臂），
  在下次被 check 时会点名 STALE / 数值不符，需按链跑一次。
- `etf_book_cap_policy_arms` / `etf_book_universe_leg_impact` 两条 check 当前报
  `STALE: panel 2026-11-27 behind daily lane 2026-11-30`——那是数据推进，不是本次改动。
- **sz159650 陈旧可选腿未处置**：它自身尾 bar 2026-11-25，比面板尾低 2 个 session，
  仍过双闸，两臂都会选到它。这是独立缺陷，应走预注册（策略口径变更），本轮不动。
- S6 全链（429 腿）未跑。
